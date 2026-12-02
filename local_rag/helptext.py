"""--help in the user's language, with required arguments, options and advanced options listed apart."""
import argparse

from i18n import tr


class Formatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        return super().add_usage(usage, actions, groups, tr("usage: ") if prefix is None else prefix)


def dress(parser):
    """Translated headings and -h for a parser made with add_help=False and formatter_class=Formatter."""
    parser._positionals.title = tr("required")
    parser._optionals.title = tr("options")
    parser.add_argument("-h", "--help", action="help", default=argparse.SUPPRESS, help=tr("show this help and exit"))
    return parser


def new_parser(**options):
    return dress(argparse.ArgumentParser(formatter_class=Formatter, add_help=False, **options))


def subcommand(commands, name, text, **options):
    """A subcommand listed with its description; text=None keeps it out of the list (it still works)."""
    listed = {} if text is None else {"help": text}
    return dress(commands.add_parser(name, description=text, formatter_class=Formatter, add_help=False, **listed,
                                     **options))


def advanced(parser):
    return parser.add_argument_group(tr("advanced options"))
