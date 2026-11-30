# Offline bundle files

Files for installing on a PC without internet access (for example a company network).
On a PC with internet access, run `local-rag pack "<external drive>/local-rag" --os windows` (or ask your AI tool to
"prepare an offline bundle on the E drive"); this folder is filled and copied to the drive.

| Folder | Contents | Size |
| --- | --- | --- |
| `wheels/` | sqlite-vec for Windows, macOS and Linux, and pypdf. In the repository | about 2MB |
| `ollama/windows/` | Ollama installer `OllamaSetup.exe` | about 1.9GB |
| `ollama/mac/` | Ollama app `Ollama-darwin.zip` | about 230MB |
| `python/` | Portable Python (python-build-standalone), used only when the PC has no suitable Python | 25 to 80MB each |
| `models/` | The chosen embedding models (same layout as Ollama's model folder) | 0.05 to 5GB per model |
| `MANIFEST.json` | Downloaded files and sizes, models and the default model | |

When this folder has the files, `install` uses them and does not go online.
