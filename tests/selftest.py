#!/usr/bin/env python3
"""local-rag self-test.

Creates test documents and indexes in a temporary folder, runs the local-rag command end to end, then deletes everything.
The real indexes (indexes folder) are not touched. Ollama and an embedding model are required.
The last group (path handling) runs without Ollama and also checks Windows paths as strings.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path, PurePosixPath, PureWindowsPath

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(KIT / "local_rag"))
import kit  # noqa: E402
import cli as rag  # noqa: E402
from i18n import tr  # noqa: E402

LAUNCHER = KIT / "bin" / ("local-rag.cmd" if os.name == "nt" else "local-rag")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(ok)
    print(f"[{'pass' if ok else 'fail'}] {name}" + ("" if ok or not detail else f"\n        {detail}"), flush=True)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Runner:
    def __init__(self, index_dir):
        # On slow PCs the estimate can pass 20 seconds and auto refresh is skipped, so tests use a high limit.
        # The CLI answers in Korean so the assertions on its output text keep working in any UI language.
        self.env = dict(os.environ, RAG_INDEX_DIR=str(index_dir), RAG_AUTO_REFRESH_LIMIT="100000", LOCAL_RAG_LANG="ko")

    def __call__(self, *args, cwd=None):
        result = subprocess.run([str(LAUNCHER), *args], env=self.env, capture_output=True, encoding="utf-8", errors="replace",
                                cwd=cwd)
        return result.returncode, result.stdout + result.stderr

    def json(self, *args):
        code, output = self(*args, "--json")
        try:
            return json.loads(output[output.index("{"):]) if code == 0 else None
        except ValueError:
            return None


def top_file(run, question, name):
    data = run.json("search", question, "--name", name, "-k", "3")
    return data["results"][0]["path"] if data and data["results"] else None


def collection(run, name):
    data = run.json("list")
    for item in (data or {}).get("collections", []):
        if item["name"] == name:
            return item
    return None


def end_to_end(base):
    run = Runner(base / "indexes")
    docs = base / "팀 문서" / "docs-a"
    write(docs / "출장 규정.md", "# 출장 규정\n\n국내 출장 일비는 하루 3만 원입니다. 출장 신청은 출발 3일 전까지 팀장에게 합니다.\n")
    write(docs / unicodedata.normalize("NFD", "휴가 안내.md"), "# 휴가 안내\n\n입사 첫해 연차는 11일입니다. 반차는 오전과 오후로 나누어 씁니다.\n")
    write(docs / "장비 점검.md", "# 장비 점검\n\n온도 센서는 매주 월요일에 교정합니다. 측정 오차가 0.5도를 넘으면 교체합니다.\n\n"
                              "```bash\n# 이 줄은 제목이 아닙니다\necho check\n```\n")
    (docs / "._출장 규정.md").write_bytes(b"\x00\x05\x16\x07" + b"\x00" * 60)
    (docs / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    try:
        subprocess.run(["git", "init", "-q", str(docs)], check=False, capture_output=True)
    except OSError:
        pass  # Without git, the test scans the folder directly.

    code, scan = run("scan", str(docs))
    found = re.search(r"제안 이름: (\S+)", scan)
    name = found.group(1) if found else "?"
    check(tr("1. scan: 3 targets, suggested name is 'parent-folder-hash', hidden files (._, .DS_Store) are not counted"),
          code == 0 and "색인 대상: 3개" in scan and re.fullmatch(r"[a-z0-9가-힣-]*docs-a-[0-9a-f]{4}", name) is not None
          and "바이너리" not in scan, scan)
    code, output = run("index", str(docs), "--desc", "시험 문서", "--auto-refresh", "on")
    item = collection(run, name)
    check(tr("2. index on a new folder works with --desc and --auto-refresh together"),
          code == 0 and item and item["description"] == "시험 문서" and item["files"] == 3, output)
    estimate = int(scan.split("예상 ")[1].split("개")[0]) if "예상 " in scan else -1
    check(tr("3. The chunk count estimated by scan matches the actual chunk count"), item is not None and item["chunks"] == estimate,
          tr("expected {expected}, actual {actual}", expected=estimate, actual=item and item["chunks"]))
    answers = {"출장 가면 하루에 얼마 받아?": "출장 규정.md", "신입 사원 연차는 며칠이야?": "휴가 안내.md",
               "센서 교정은 언제 해?": "장비 점검.md"}
    got = {question: top_file(run, question, name) for question in answers}
    check(tr("4. Each question ranks the right Korean file first (file names created in NFD are stored as NFC)"),
          all(got[q] == a for q, a in answers.items()) and all(unicodedata.is_normalized("NFC", p or "") for p in got.values()),
          json.dumps(got, ensure_ascii=False))
    data = run.json("search", "센서 교정 주기", "--name", name, "-k", "5")
    titles = [result["title"] for result in (data or {}).get("results", [])]
    check(tr("5. # lines inside code blocks are not treated as headings"), data is not None and "이 줄은 제목이 아닙니다" not in " ".join(titles), str(titles))
    check(tr("6. --json results include rank, similarity, full file path and notices"),
          data is not None and data["results"] and {"rank", "similarity", "file", "path", "text"} <= set(data["results"][0])
          and isinstance(data["notices"], list), str(data)[:300])

    write(docs / "출장 규정.md", "# 출장 규정\n\n국내 출장 일비는 하루 5만 원으로 올랐습니다. 출장 신청은 출발 3일 전까지 합니다.\n")
    (docs / "장비 점검.md").unlink()
    code, output = run("search", "출장 일비는 얼마야?", "--name", name, "-k", "3")
    check(tr("7. Changing one file and deleting another is picked up at search time"),
          code == 0 and "5만 원" in output and "장비 점검.md" not in output and "자동 갱신: 1개 파일, 지운 파일 1개" in output, output)

    moved = docs.parent / "docs-a-옮김"
    docs.rename(moved)
    code, output = run("index", "--name", name)
    item = collection(run, name)
    check(tr("8. When the source folder is missing, nothing is deleted and local-rag move is suggested"), item and item["files"] == 2 and "rag move" in output, output)
    code, output = run("search", "연차", "--name", name, "-k", "1")
    check(tr("9. When the source folder is missing, search uses the existing index and suggests local-rag move"), code == 0 and "휴가 안내.md" in output and "rag move" in output, output)
    other = base / "다른 폴더"
    write(other / "메모.md", "# 메모\n\n회의실 예약은 사내 포털에서 합니다.\n")
    code, output = run("index", str(other), "--name", name)
    check(tr("10. Using the same name for another folder is refused, suggesting local-rag move or another name"),
          code != 0 and f"rag move {name}" in output and "--name" in output, output)
    code, preview = run("move", name, str(moved), "--plan")
    still = collection(run, name)
    check(tr("11. local-rag move --plan only previews"),
          code == 0 and "내용이 같은 파일 2개" in preview and still and Path(still["source"]).name == "docs-a", preview)
    code, output = run("move", name, str(moved))
    code2, dry = run("index", "--name", name, "--dry-run")
    check(tr("12. local-rag move changes the folder without --yes, with nothing to re-embed or delete"),
          code == 0 and "다시 임베딩할 파일: 0개" in dry and "지울 파일: 0개" in dry, output + dry)

    nfd_copy = base / "외장 드라이브 흉내" / "docs-a"
    for path in moved.iterdir():
        if path.is_file():
            target = nfd_copy / unicodedata.normalize("NFD", path.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    code, output = run("move", name, str(nfd_copy), "--yes")
    code2, dry = run("index", "--name", name, "--dry-run")
    code3, update = run("index", "--name", name)
    item = collection(run, name)
    check(tr("13. Moving to a copy whose file names became NFD reuses the index without duplicates"),
          "내용이 같은 파일 2개" in output and "다시 임베딩할 파일: 0개" in dry and item and item["files"] == 2, output + dry + update)

    code, output = run("search", "출장 \"일비\" 100% 얼마?", "--name", name, "-k", "1")
    check(tr("14. Question with Korean, spaces, quotes and %"), code == 0 and "출장 규정.md" in output, output)
    write(nfd_copy / "이모지.md", "# 이모지\n\n축하 메시지에는 🎉 이모지를 씁니다.\n")
    code, output = run("search", "축하 메시지", "--name", name, "-k", "1")
    check(tr("15. Piping a document with characters outside CP949 does not crash"), code == 0 and "이모지.md" in output, output)

    def existing(name):
        # NTFS keeps NFD names as they are, so find the name on disk and edit that file.
        found = [path for path in nfd_copy.iterdir() if unicodedata.normalize("NFC", path.name) == name]
        return found[0] if found else nfd_copy / name

    write(existing("출장 규정.md"), "# 출장 규정\n\n국내 출장 일비는 하루 6만 원입니다.\n")
    write(existing("이모지.md"), "# 이모지\n\n축하 메시지에는 박수 이모지를 씁니다.\n")
    code, only = run("index", "--name", name, "--only", "출장*", "--dry-run")
    code2, single = run("index", "--name", name, "--file", "이모지.md")
    code3, after = run("index", "--name", name, "--dry-run")
    check(tr("16. --only takes only matching files, --file only the given file, --dry-run saves nothing"),
          "다시 임베딩할 파일: 1개" in only and "다시 임베딩한 파일: 1개" in single and "다시 임베딩할 파일: 1개" in after,
          only + single + after)
    run("index", "--name", name, "--auto-refresh", "off")
    code, output = run("search", "출장 일비", "--name", name, "-k", "1")
    check(tr("17. With auto refresh off, search does not refresh and only shows a notice"), "자동 갱신이 꺼져 있어" in output and "6만 원" not in output, output)
    code, output = run("remove", name)
    code, planned = run("remove", name, "--plan", "--yes")
    check(tr("18. remove --plan, or remove without --yes and without a terminal, deletes nothing"),
          collection(run, name) is not None and "--yes" in output, output + planned)
    code, output = run("remove", name, "--yes")
    check(tr("19. remove --yes deletes only the index and keeps the source files"), collection(run, name) is None and existing("출장 규정.md").exists(), output)


def job_checks(base):
    """The AI tool returns early and runs the same index again, or the indexing process dies."""
    import joblock
    index_dir = base / "job-indexes"
    run = Runner(index_dir)
    env = dict(run.env, RAG_TEST_DELAY="1.5")
    docs = base / "작업 시험" / "docs"
    for number, topic in enumerate(["회의실", "주차", "택배", "식당"]):
        write(docs / f"{topic}.md", f"# {topic} 안내\n\n{topic} 이용 시간은 오전 {number + 8}시부터입니다.\n")
    python, script = str(kit.venv_python()), str(KIT / "local_rag" / "cli.py")

    other = base / "작업 시험" / "docs-kill"
    for path in docs.iterdir():
        write(other / path.name, path.read_text(encoding="utf-8"))

    def start(name, folder=docs):
        return subprocess.Popen([python, script, "index", str(folder), "--name", name], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")

    def wait_until(condition, seconds=120):
        end = time.time() + seconds
        while time.time() < end and not condition():
            time.sleep(0.2)
        return condition()

    def kill(process):
        if os.name == "nt":  # The venv python.exe starts the real Python as a child, so kill the whole tree.
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        else:
            process.kill()
        process.wait()

    jobs = index_dir / ".jobs"
    first = start("job-test")
    ready = wait_until(lambda: joblock.is_running(jobs, "job-test") and (index_dir / "job-test.db").exists())
    code, searched = run("search", "주차 시간", "--name", "job-test", "-k", "1")
    still = joblock.is_running(jobs, "job-test")
    second = subprocess.run([python, script, "index", str(docs), "--name", "job-test"], env=env, capture_output=True,
                            encoding="utf-8", errors="replace")
    out1 = first.communicate()[0]
    out2 = second.stdout + second.stderr
    item = collection(run, "job-test")
    check(tr("32. Searching during indexing does not wait, uses the index built so far and says so"),
          ready and code == 0 and ("색인하는 중이라" in searched or not still), searched)
    # If the second run starts late and the first one already ended, a plain update (0 changed files) is also correct.
    check(tr("33. Running the same index twice at once: the second run attaches to the running job and shows its result, with no duplicate chunks"),
          first.returncode == 0 and second.returncode == 0 and joblock.END_MARK in out2
          and ("진행 중입니다" in out2 or "다시 임베딩한 파일: 0개" in out2)
          and item is not None and item["files"] == 4 and item["chunks"] == 4, out1 + "\n---\n" + out2)

    slow = dict(env, RAG_TEST_DELAY="3")
    holder = subprocess.Popen([python, script, "index", str(other), "--name", "job-kill"], env=slow,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    wait_until(lambda: joblock.is_running(jobs, "job-kill"))
    follower = subprocess.Popen([python, script, "index", str(other), "--name", "job-kill"], env=slow,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    lines = []
    reader = threading.Thread(target=lambda: lines.extend(follower.stdout), daemon=True)
    reader.start()
    attached = wait_until(lambda: any("진행 중입니다" in line for line in lines) or follower.poll() is not None)
    attached = attached and any("진행 중입니다" in line for line in lines) and holder.poll() is None
    if attached:
        kill(holder)
    else:
        holder.wait()
    follower.wait()
    reader.join(10)
    out = "".join(lines)
    item = collection(run, "job-kill")
    check(tr("34. If the indexing process dies, the attached run continues the job to the end"),
          follower.returncode == 0 and (not attached or "이어서 진행합니다" in out) and item is not None
          and item["files"] == 4 and item["chunks"] == 4, out)


def pure_checks(base):
    raw = "%USERPROFILE%\\AppData\\Local\\Microsoft\\WindowsApps;C:\\Old\\local-rag\\bin;C:\\Tools"
    value = kit.windows_path_value(raw, "D:\\local-rag\\bin", ["C:\\Old\\local-rag\\bin"])
    again = kit.windows_path_value(value, "D:\\local-rag\\bin", ["C:\\Old\\local-rag\\bin"])
    removed = kit.windows_path_value(value, "", ["D:\\local-rag\\bin"])
    check(tr("20. Windows Path: drops old paths, appends once at the end, keeps variables unexpanded, can also remove"),
          value == "%USERPROFILE%\\AppData\\Local\\Microsoft\\WindowsApps;C:\\Tools;D:\\local-rag\\bin" and again == value
          and removed == "%USERPROFILE%\\AppData\\Local\\Microsoft\\WindowsApps;C:\\Tools", value)
    nfd = unicodedata.normalize("NFD", "C:/Users/A/문서/")
    check(tr("21. Windows folder comparison ignores case, separators, trailing separators and Korean normalization"),
          rag.path_key(nfd, windows=True) == rag.path_key("c:\\users\\a\\문서", windows=True)
          and rag.path_key("/Users/a/문서/", windows=False) == rag.path_key(unicodedata.normalize("NFD", "/Users/a/문서"), windows=False))
    long_path = "C:\\" + "가" * 250 + "\\a.md"
    check(tr("22. \\\\?\\ prefix for long Windows paths and network paths"),
          rag.windows_long_path(long_path).startswith("\\\\?\\C:\\") and rag.windows_long_path("C:\\short.md") == "C:\\short.md"
          and rag.windows_long_path("\\\\server\\share\\" + "a" * 250).startswith("\\\\?\\UNC\\server\\share\\"))
    check(tr("23. Windows drive detection (for external drives)"),
          kit.windows_drive("E:\\local-rag") == "e:" and kit.windows_drive("\\\\nas\\team\\docs") == "\\\\nas\\team"
          and kit.windows_drive("C:\\Users\\a") != kit.windows_drive("E:\\local-rag"))
    block = kit.shell_block(PurePosixPath("/Users/a/내 폴더/it's"))
    text = kit.text_with_block("export A=1\n", block)
    replaced = kit.text_with_block(text, kit.shell_block(PurePosixPath("/Users/a/new")))
    check(tr("24. Shell profile block: add, replace, remove, paths with spaces and single quotes"),
          text.count(kit.BLOCK_START) == 1 and "'/Users/a/내 폴더/it'\"'\"'s'" in text and "/Users/a/new" in replaced
          and replaced.count(kit.BLOCK_START) == 1 and kit.text_with_block(replaced, "") == "export A=1\n\n", text)
    jsonc = ('{\n    // 내 설정\n    "editor.fontSize": 14,\n    "chat.tools.terminal.autoApprove": {\n'
             '        "/^npm test$/": true,\n        "/^local-rag remove( |$)/": true, // 내가 바꾼 값\n    },\n}\n')
    new_text = kit.settings_with_rules(jsonc)
    parsed = kit.jsonc_loads(new_text)
    rules = parsed["chat.tools.terminal.autoApprove"]
    check(tr("25. Adding rules to VS Code settings (with comments and trailing commas) keeps comments and user values"),
          "// 내 설정" in new_text and "// 내가 바꾼 값" in new_text and rules["/^local-rag remove( |$)/"] is True
          and rules["/^npm test$/"] is True and rules["/^local-rag (search|list|scan|check)( |$)/"] is True
          and kit.settings_with_rules(new_text) == new_text, new_text)
    empty = kit.jsonc_loads(kit.settings_with_rules(""))
    plain = kit.jsonc_loads(kit.settings_with_rules('{"a": 1}'))
    check(tr("26. Rules are added to an empty settings file and to settings without rules"),
          len(empty["chat.tools.terminal.autoApprove"]) == len(kit.APPROVE_RULES) and plain["a"] == 1
          and len(plain["chat.tools.terminal.autoApprove"]) == len(kit.APPROVE_RULES))
    names = [path.name for path in (KIT / "offline" / "wheels").glob("*.whl") if not path.name.startswith("._")]
    expected = [("windows", "amd64"), ("mac", "arm64"), ("mac", "x86_64"), ("linux", "x86_64"), ("linux", "aarch64")]
    picked = {pair: [name for name in names if kit.wheel_tag_matches(name, *pair)] for pair in expected}
    check(tr("27. Exactly one offline sqlite-vec wheel for each operating system"), all(len(found) == 1 for found in picked.values()),
          json.dumps({f"{a}-{b}": c for (a, b), c in picked.items()}, ensure_ascii=False))

    project = base / "내 프로젝트"
    (project / ".git").mkdir(parents=True)
    (project / "docs" / "규정").mkdir(parents=True)
    other_project = base / "다른 곳" / "내 프로젝트"
    (other_project / "AGENTS.md").parent.mkdir(parents=True)
    (other_project / "AGENTS.md").write_text("# 안내\n", encoding="utf-8")
    (other_project / "docs").mkdir()
    first, again = rag.suggest_name(project / "docs"), rag.suggest_name(project / "docs")
    second, nested = rag.suggest_name(other_project / "docs"), rag.suggest_name(project / "docs" / "규정")
    check(tr("28. Collection name: project-folder-hash, the same folder gets the same name, no clash with another project of the same name"),
          re.fullmatch(r"내-프로젝트-docs-[0-9a-f]{4}", first) is not None and first == again and second != first
          and second.startswith("내-프로젝트-docs-") and re.fullmatch(r"내-프로젝트-docs-규정-[0-9a-f]{4}", nested) is not None,
          f"{first} {second} {nested}")
    gemma = rag.embedding_text("출장 규정.md", "일비", "하루 3만 원 {text}", "embeddinggemma:300m")
    qwen = rag.embedding_text("출장 규정.md", "일비", "하루 3만 원", "qwen3-embedding:0.6b")
    query = rag.fill(rag.model_profile("embeddinggemma:300m")["query"], {"question": "일비는?"})
    unknown = rag.model_profile("some-model:latest")
    check(tr("29. Document and question format per model (none for models not in the list), braces in the text are kept"),
          gemma == "title: 출장 규정.md > 일비 | text: 하루 3만 원 {text}" and qwen == "출장 규정.md > 일비\n하루 3만 원"
          and query == "task: search result | query: 일비는?" and unknown["query"] == "{question}", f"{gemma!r} {qwen!r} {query!r}")
    block, inside = [], False
    for line in (KIT / "bin" / "local-rag.cmd").read_text(encoding="utf-8").splitlines():
        if line.strip().endswith("("):
            inside = True
            continue
        if inside and line.strip() == ")":
            inside = False
            continue
        if inside:
            block.append(line)
    check(tr("30. No parentheses inside if blocks of local-rag.cmd (otherwise every local-rag command stops with a syntax error on Windows)"),
          block and not any("(" in line or ")" in line for line in block), "\n".join(block))
    section = kit.machine_section(PureWindowsPath("C:/Users/학생/local-rag") if os.name == "nt" else Path("/Users/a/local-rag"))
    check(tr("31. Section with this PC's local-rag launcher appended to the installed skill (full path, install folder)"),
          kit.MACHINE_HEADING in section and "Install folder: `" in section and ("local-rag.cmd" in section if os.name == "nt" else "/bin/local-rag" in section),
          section)



def make_zip(path, members):
    import zipfile
    with zipfile.ZipFile(path, "w") as bundle:
        for name, text in members.items():
            bundle.writestr(name, text)
    return path.read_bytes()


def minimal_pdf(text):
    """A one-page PDF with a text layer, built by hand (no PDF library needed to make it)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def library_checks(base):
    import loaders
    import mcp
    import recommend
    folder = base / "formats"
    folder.mkdir(parents=True, exist_ok=True)
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    docx = make_zip(folder / "a.docx", {"word/document.xml": (
        f'<w:document {w}><w:body>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>출장 규정</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>국내 출장 일비는 하루 3만 원입니다.</w:t></w:r></w:p>'
        '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>구분</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>금액</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
        '<w:p><w:pPr><w:pStyle w:val="21"/></w:pPr><w:r><w:t>숙박</w:t></w:r></w:p>'
        '<w:sdt><w:sdtContent><w:p><w:r><w:t>양식 안의 글</w:t></w:r></w:p></w:sdtContent></w:sdt>'
        '</w:body></w:document>'),
        "word/styles.xml": f'<w:styles {w}><w:style w:styleId="21"><w:name w:val="heading 2"/></w:style></w:styles>'})
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    pns = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    pptx = make_zip(folder / "b.pptx", {
        "ppt/slides/slide2.xml": f'<p:sld {pns} {a}><p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>Second</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
        "ppt/slides/slide1.xml": f'<p:sld {pns} {a}><p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>Battery</a:t></a:r></a:p></p:txBody></p:sp><p:sp><p:txBody><a:p><a:r><a:t>Charge for 3 hours.</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>'})
    s = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    xlsx = make_zip(folder / "c.xlsx", {
        "xl/workbook.xml": f'<workbook {s}><sheets><sheet name="Budget" sheetId="1"/></sheets></workbook>',
        "xl/sharedStrings.xml": f'<sst {s}><si><t>Item</t></si><si><t>Cost</t></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet {s}><sheetData><row><c t="s"><v>0</v></c><c t="s"><v>1</v></c></row><row><c t="inlineStr"><is><t>Laptop</t></is></c><c><v>1200</v></c></row></sheetData></worksheet>'})
    hp = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'
    hwpx = make_zip(folder / "d.hwpx", {"Contents/section0.xml": f'<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" {hp}><hp:p><hp:run><hp:t>연차는 11일입니다.<hp:lineBreak/>반차는 오전<hp:tab/>오후</hp:t></hp:run></hp:p></hs:sec>'})
    html = "<html><head><style>p{}</style><script>x=1</script></head><body><h2>Remote work</h2><p>Up to 2 days a week.</p></body></html>".encode()
    bomb = make_zip(folder / "e.docx", {"word/document.xml": '<!DOCTYPE x [<!ENTITY a "aaaa">]><w:document/>'})
    texts = {}
    for name, data in (("a.docx", docx), ("b.pptx", pptx), ("c.xlsx", xlsx), ("d.hwpx", hwpx), ("f.html", html)):
        try:
            texts[name] = loaders.load(name, data)
        except Exception as error:
            texts[name] = f"ERROR {error}"
    try:
        loaders.load("e.docx", bomb)
        refused = False
    except loaders.LoadError:
        refused = True
    check(tr("35. Documents: .docx, .pptx, .xlsx, .hwpx and .html become text with headings; a DTD is refused"),
          texts["a.docx"].startswith("# 출장 규정") and "3만 원" in texts["a.docx"] and "구분 | 금액" in texts["a.docx"]
          and "## 숙박" in texts["a.docx"] and "양식 안의 글" in texts["a.docx"] and "반차는 오전\t오후" in texts["d.hwpx"]
          and texts["b.pptx"].index("# Slide 1: Battery") < texts["b.pptx"].index("# Slide 2: Second")
          and "Charge for 3 hours." in texts["b.pptx"] and "# Budget" in texts["c.xlsx"] and "Laptop | 1200" in texts["c.xlsx"]
          and "연차는 11일입니다." in texts["d.hwpx"] and "## Remote work" in texts["f.html"] and "x=1" not in texts["f.html"]
          and refused, json.dumps(texts, ensure_ascii=False))
    if loaders.pdf_available():
        pdf_text = loaders.load("g.pdf", minimal_pdf("Overtime needs approval by Friday"))
        check(tr("36. PDF: the text layer is read page by page"),
              "# Page 1" in pdf_text and "Overtime needs approval" in pdf_text, pdf_text)
    else:
        check(tr("36. PDF: without pypdf, PDF files are skipped with a reason"),
              "pypdf" in str(_load_error(loaders, "g.pdf", minimal_pdf("x"))))
    sys.path.insert(0, str(KIT / "tests"))
    import check_i18n
    used = check_i18n.messages(sorted(str(path) for path in (KIT / "local_rag").glob("*.py")) + [str(Path(__file__))])
    table = check_i18n.load("ko")
    missing = [text for text in used if text not in table or check_i18n.fields(text) != check_i18n.fields(table[text])]
    check(tr("37. Every message has a Korean translation with the same placeholders"), not missing, "\n".join(missing[:10]))
    scripts = (KIT / "install.sh").read_text(encoding="utf-8") + (KIT / "install.ps1").read_text(encoding="utf-8")
    ascii_ps1 = (KIT / "install.ps1").read_bytes().isascii()
    check(tr("38. install.sh, install.ps1 and the installer use the same portable Python release; install.ps1 is ASCII"),
          scripts.count(kit.PORTABLE_PYTHON_TAG) >= 2 and scripts.count(kit.PORTABLE_PYTHON_VERSION) >= 2 and ascii_ps1)
    jsonc = ('{\n    // mine\n    "chat.tools.terminal.autoApprove": {\n        "/^npm test$/": true,\n'
             '        "/^rag (search|list|scan|check)( |$)/": true,\n        "/^rag remove( |$)/": true, // changed by me\n'
             '        "/^rag models( --json)?$/": true\n    },\n}\n')
    cleaned = kit.settings_without_rules(jsonc, kit.OLD_APPROVE_RULES)
    rules = kit.jsonc_loads(cleaned)["chat.tools.terminal.autoApprove"]
    check(tr("39. Taking over the older kit removes only its own auto-approve rules; comments and changed values stay"),
          "// mine" in cleaned and rules.get("/^npm test$/") is True and rules.get("/^rag remove( |$)/") is True
          and "/^rag (search|list|scan|check)( |$)/" not in rules and "/^rag models( --json)?$/" not in rules
          and kit.settings_without_rules(cleaned, kit.OLD_APPROVE_RULES) == cleaned, cleaned)
    cpu = {"memory_gb": 8, "cpu_count": 4, "gpu": {"kind": None}}
    mac16 = {"memory_gb": 16, "cpu_count": 10, "gpu": {"kind": "apple", "name": "M2"}}
    nvidia = {"memory_gb": 32, "cpu_count": 8, "gpu": {"kind": "nvidia", "name": "RTX", "vram_gb": 8}}
    office = {"memory_gb": 16, "cpu_count": 8, "gpu": {"kind": None}}
    tiers = [recommend.capability(env) for env in (cpu, mac16, nvidia, office)]
    english = {entry["name"] for entry in recommend.catalog()[0] if entry.get("languages") == "en"}
    picks = [item["name"] for env in (cpu, mac16, nvidia, office) for item in
             recommend.recommend(dict(env, os="windows", machine="amd64", free_disk_gb=100), "ko")]
    allowed = {entry["name"]: entry.get("tier") for entry in recommend.catalog()[0]}
    light = [item["name"] for item in recommend.recommend(dict(cpu, os="windows", machine="amd64", free_disk_gb=100), "ko")]
    check(tr("40. Recommendation: hardware tiers, no English-only model for Korean documents, light models for weak PCs"),
          tiers == ["light", "large", "large", "standard"] and not english & set(picks) and picks
          and all(allowed[name] == "light" for name in light), f"{tiers} {picks}")
    data = json.loads((KIT / "models.json").read_text(encoding="utf-8"))
    names = [entry["name"] for entry in data["models"]]
    complete = all({"name", "label", "maker", "license", "languages", "size_mb", "ram_gb", "tier", "query", "document",
                    "note"} <= set(entry) and "{question}" in entry["query"] and "{text}" in entry["document"]
                   and entry["tier"] in recommend.TIER_ORDER and ":" in entry["name"] for entry in data["models"])
    check(tr("41. models.json: every model has a format, size, tier and note, and the default is listed"),
          complete and data["default"] in names and len(names) == len(set(names)))
    section = kit.machine_section(Path("/tmp/x"))
    expected_folder = str(Path("/tmp/x"))
    old_line = "키트 폴더: `/old/kit`"
    import re as _re
    found = [_re.search(r"^(?:Install folder|키트 폴더): `(.+)`$", text, _re.M).group(1) for text in (section, old_line)]
    initialize = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                             "params": {"protocolVersion": "2025-06-18", "capabilities": {}}})
    tools = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    unknown = mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "nope"})
    note = mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
    check(tr("42. MCP server answers initialize, tools/list and unknown methods; skill section keeps the install folder"),
          initialize["result"]["protocolVersion"] == "2025-06-18" and {tool["name"] for tool in tools["result"]["tools"]}
          == {"search", "list_collections"} and unknown["error"]["code"] == -32601 and note is None
          and found == [expected_folder, "/old/kit"], f"{found} {initialize} {unknown}")


def install_folder_checks(base):
    empty = base / "home-empty"
    empty.mkdir()
    other = base / "home-project"
    (other / "docs").mkdir(parents=True)
    (other / "README.md").write_text("mine", encoding="utf-8")
    portable_only = base / "home-python"
    (portable_only / "python").mkdir(parents=True)
    check(tr("44. Install refuses a folder that already holds other files (an empty or local-rag folder is fine)"),
          not kit.foreign_folder(empty) and kit.foreign_folder(other) and not kit.foreign_folder(portable_only)
          and not kit.foreign_folder(KIT) and not kit.foreign_folder(base / "missing"))


def version_checks():
    changelog = KIT / "CHANGELOG.md"
    top = re.search(r"^## (\S+) - ", changelog.read_text(encoding="utf-8"), re.M) if changelog.is_file() else None
    compared = [kit.is_newer("3.10.0", "3.9.1"), kit.is_newer("3.1.0", "3.1.0"), kit.is_newer("2.9.9", "3.0.0"),
                kit.is_newer("main", "3.1.0")]
    check(tr("45. Version: X.Y.Z, the same as the top of CHANGELOG.md and the installed copy; versions compare as numbers"),
          kit.version_key(rag.TOOL_VERSION) is not None and top is not None and top.group(1) == rag.TOOL_VERSION
          and kit.program_version(KIT) == rag.TOOL_VERSION and compared == [True, False, False, None],
          f"{rag.TOOL_VERSION} {top and top.group(1)} {compared}")


def project_checks(base):
    import project
    root = base / "project-pure"
    (root / "docs").mkdir(parents=True)
    found = root / "local-rag.json"
    found.write_text('{"collections": []}', encoding="utf-8")
    inside = project.entry_folder(found, {"path": "docs"}) == (root / "docs").resolve()
    refused = []
    for value in ("../outside", "/etc", "C:/Windows", "docs/../../outside", ""):
        try:
            project.entry_folder(found, {"path": value})
            refused.append(False)
        except project.ProjectFileError:
            refused.append(True)
    live = {"/live", "/new"}
    entries = [{"id": "a1", "name": "wiki", "model": "m", "folder": "/new"},
               {"id": "b2", "name": "gone", "model": "m", "folder": "/missing"}]

    def decide(collections):
        result = project.plan_sync(entries, collections, lambda one, two: bool(one) and one == two,
                                   lambda folder: folder in live)
        first = result[0]
        return first["action"], first["move_from"], first["rebuild"], result[1]["action"]

    cases = [
        decide([]),
        decide([{"name": "wiki", "id": "a1", "source": "/new", "model": "m"}]),
        decide([{"name": "wiki", "id": "a1", "source": "/old", "model": "m"}]),
        decide([{"name": "wiki", "id": "a1", "source": "/live", "model": "m"}]),
        decide([{"name": "wiki", "id": "zz", "source": "/other", "model": "m"}]),
        decide([{"name": "wiki", "id": "a1", "source": "/new", "model": "other"}]),
        decide([{"name": "wiki", "id": None, "source": "/old", "model": "m"}]),
    ]
    expected = [("create", None, False, "folder-missing"), ("update", None, False, "folder-missing"),
                ("move", "/old", False, "folder-missing"), ("copy-in-use", None, False, "folder-missing"),
                ("name-taken", None, False, "folder-missing"), ("update", None, True, "folder-missing"),
                ("move", "/old", False, "folder-missing")]
    check(tr("50. local-rag.json: paths outside the project are refused; sync decides create, update, move, copy in "
             "use, name taken and rebuild"), inside and all(refused) and cases == expected, f"{refused} {cases}")


def help_checks():
    import argparse
    missing = []

    def walk(parser, path):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub in action.choices.items():
                    has_help = any(isinstance(item, argparse._HelpAction) for item in sub._actions)
                    if has_help and not sub.description:
                        missing.append(" ".join(path + [name]))
                    walk(sub, path + [name])
            elif action.help is None:
                missing.append(" ".join(path + [action.option_strings[0] if action.option_strings else action.dest]))

    walk(rag.build_parser(), ["local-rag"])
    walk(kit.build_parser(), ["local-rag"])
    texts = []
    for parser in (rag.build_parser(), kit.build_parser()):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                texts += [sub.format_help() for sub in action.choices.values()
                          if any(isinstance(item, argparse._HelpAction) for item in sub._actions)]
    check(tr("46. Every command has a description and every option a help text in --help"), not missing and texts,
          ", ".join(missing))


def _load_error(loaders, name, data):
    try:
        loaders.load(name, data)
    except loaders.LoadError as error:
        return error
    return None


def project_end_to_end(base):
    """local-rag.json: index writes it, sync reconnects a project cloned again elsewhere and makes it on another PC."""
    run = Runner(base / "project-indexes")
    first = base / "project-a"
    (first / ".git").mkdir(parents=True)
    write(first / "docs" / "휴가 안내.md", "# 휴가 안내\n\n입사 첫해 연차는 11일입니다.\n")
    write(first / "docs" / "출장 규정.md", "# 출장 규정\n\n국내 출장 일비는 3만 원입니다.\n")
    code, output = run("index", str(first / "docs"), "--desc", "project test")
    try:
        written = json.loads((first / "local-rag.json").read_text(encoding="utf-8"))
        entry = written["collections"][0]
    except (OSError, ValueError, KeyError, IndexError):
        written, entry = None, {}
    item = collection(run, entry.get("name", "")) or {}
    check(tr("47. index writes the collection into the project's local-rag.json (id, name, relative path, model)"),
          code == 0 and entry.get("path") == "docs" and entry.get("id") and item.get("id") == entry.get("id")
          and entry.get("model") == item.get("model"), output + json.dumps(written, ensure_ascii=False))
    second = base / "project-b"
    shutil.copytree(first, second)
    shutil.rmtree(first)
    before = (second / "local-rag.json").read_text(encoding="utf-8")
    code, output = run("sync", str(second))
    code2, dry = run("index", "--name", entry.get("name", "x"), "--dry-run")
    moved = collection(run, entry.get("name", "")) or {}
    check(tr("48. local-rag sync connects the collection to the project cloned again at another path, without "
             "embedding again"),
          code == 0 and Path(moved.get("source", "")) == (second / "docs").resolve() and moved.get("id") == entry.get("id")
          and "다시 임베딩할 파일: 0개" in dry and (second / "local-rag.json").read_text(encoding="utf-8") == before,
          output + dry)
    empty = base / "no-project"
    empty.mkdir()
    code, found = run("search", "입사 첫해 연차", cwd=second / "docs")
    code2, by_folder = run("search", "입사 첫해 연차", "--name", "docs", cwd=second)
    code3, refreshed = run("index", cwd=second)
    code4, nothing = run("search", "입사 첫해 연차", cwd=empty)
    check(tr("51. In a project, search needs no --name or --all, --name also takes the folder name, and index alone "
             "refreshes the project"),
          code == 0 and "휴가 안내.md" in found and code2 == 0 and "휴가 안내.md" in by_folder and code3 == 0
          and code4 != 0 and "--all" in nothing, found + by_folder + refreshed + nothing)
    other = Runner(base / "project-indexes-other-pc")
    code, output = other("sync", str(second))
    made = collection(other, entry.get("name", "")) or {}
    plain = base / "project-c"
    (plain / ".git").mkdir(parents=True)
    write(plain / "docs" / "메모.md", "# 메모\n\n회의실 예약은 사내 포털에서 합니다.\n")
    code2, output2 = other("index", str(plain / "docs"), "--no-project-file")
    check(tr("49. local-rag sync on another PC makes the same collection (same name and id); --no-project-file writes "
             "nothing"),
          code == 0 and made.get("id") == entry.get("id") and made.get("files") == 2 and code2 == 0
          and not (plain / "local-rag.json").exists(), output + output2)


def mcp_end_to_end(base):
    """The MCP server process lists collections and finds the right document."""
    index_dir = base / "mcp-indexes"
    docs = base / "mcp-docs"
    write(docs / "휴가 안내.md", "# 휴가 안내\n\n입사 첫해 연차는 11일입니다. 반차는 오전과 오후로 나누어 씁니다.\n")
    write(docs / "출장 규정.md", "# 출장 규정\n\n국내 출장 일비는 하루 3만 원입니다.\n")
    Runner(index_dir)("index", str(docs), "--name", "mcp-docs")
    env = dict(os.environ, RAG_INDEX_DIR=str(index_dir), LOCAL_RAG_LANG="ko", RAG_AUTO_REFRESH_LIMIT="100000")
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                                       "clientInfo": {"name": "selftest", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_collections", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "search", "arguments": {"question": "신입 사원 연차는 며칠이야?", "k": 3}}},
    ]
    payload = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in requests).encode("utf-8")
    result = subprocess.run([sys.executable, str(KIT / "local_rag" / "cli.py"), "mcp"], input=payload, env=env,
                            capture_output=True, timeout=300)
    answers = {}
    for line in result.stdout.decode("utf-8", errors="replace").splitlines():
        try:
            item = json.loads(line)
            answers[item.get("id")] = item
        except ValueError:
            answers["bad"] = line
    text = ((answers.get(3) or {}).get("result") or {}).get("content", [{}])[0].get("text", "")
    check(tr("43. MCP server process: only JSON on stdout, lists collections and finds the right document"),
          "bad" not in answers and 2 in answers and not answers[3]["result"]["isError"] and "휴가 안내.md" in text,
          result.stdout.decode("utf-8", errors="replace")[-800:] + result.stderr.decode("utf-8", errors="replace")[-400:])

def main():
    if os.name == "nt":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure") and not os.environ.get("PYTHONIOENCODING") and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
    only_pure = "--pure" in sys.argv
    print(tr("local-rag self-test"), flush=True)
    base = Path(tempfile.mkdtemp(prefix="local-rag-selftest-"))
    try:
        if not only_pure:
            end_to_end(base)
            mcp_end_to_end(base)
            project_end_to_end(base)
            job_checks(base)
        pure_checks(base)
        library_checks(base)
        install_folder_checks(base)
        version_checks()
        help_checks()
        project_checks(base)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    failed = RESULTS.count(False)
    print("\n" + tr("Result: {passed} passed, {failed} failed", passed=len(RESULTS) - failed, failed=failed), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
