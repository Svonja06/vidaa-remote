"""Shell completion scripts generated from the live CLI parser."""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from vidaa.keys import KNOWN_KEYS

SHELLS: tuple[str, ...] = ("bash", "zsh")


@dataclass(frozen=True)
class CommandSpec:
    name: str
    flags: tuple[str, ...]
    value_flags: tuple[str, ...]
    choices: tuple[str, ...]
    complete_keys: bool


@dataclass(frozen=True)
class ParserSpec:
    flags: tuple[str, ...]
    value_flags: tuple[str, ...]
    commands: tuple[CommandSpec, ...]


def parser_spec(parser: argparse.ArgumentParser) -> ParserSpec:
    """Collect flags, subcommands, and positional choices from ``parser``."""
    flags, value_flags = _option_info(parser)
    commands: list[CommandSpec] = []
    subparsers = _subparsers(parser)
    if subparsers is not None:
        for name, subparser in subparsers.choices.items():
            sub_flags, sub_values = _option_info(subparser)
            commands.append(
                CommandSpec(
                    name=name,
                    flags=sub_flags,
                    value_flags=sub_values,
                    choices=_positional_choices(subparser),
                    complete_keys=name == "key",
                )
            )
    return ParserSpec(flags=flags, value_flags=value_flags, commands=tuple(commands))


def render_completion(shell: str, parser: argparse.ArgumentParser) -> str:
    """Return a completion script for ``shell`` built from ``parser``."""
    spec = parser_spec(parser)
    if shell == "bash":
        return _bash(spec)
    if shell == "zsh":
        return _zsh(spec)
    raise ValueError(f"unsupported shell: {shell}")


def _subparsers(parser: argparse.ArgumentParser) -> argparse._SubParsersAction | None:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def _option_info(parser: argparse.ArgumentParser) -> tuple[tuple[str, ...], tuple[str, ...]]:
    flags: list[str] = []
    value_flags: list[str] = []
    for action in parser._actions:
        if not action.option_strings:
            continue
        flags.extend(action.option_strings)
        if action.nargs != 0:
            value_flags.extend(action.option_strings)
    return tuple(flags), tuple(value_flags)


def _positional_choices(parser: argparse.ArgumentParser) -> tuple[str, ...]:
    for action in parser._actions:
        if action.option_strings or action.dest in {"help", argparse.SUPPRESS}:
            continue
        if action.choices:
            return tuple(str(choice) for choice in action.choices)
    return ()


def _words(items: tuple[str, ...] | list[str]) -> str:
    return " ".join(items)


def _all_value_flags(spec: ParserSpec) -> tuple[str, ...]:
    flags = list(spec.value_flags)
    for command in spec.commands:
        flags.extend(command.value_flags)
    # Preserve order while dropping duplicates.
    return tuple(dict.fromkeys(flags))


def _case_pattern(flags: tuple[str, ...]) -> str:
    return "|".join(flags) if flags else "__vidaa_none__"


def _command_words(command: CommandSpec) -> str:
    parts: list[str] = []
    if command.complete_keys:
        parts.extend(sorted(KNOWN_KEYS))
    parts.extend(command.choices)
    parts.extend(command.flags)
    return _words(parts)


def _bash(spec: ParserSpec) -> str:
    commands = _words([command.name for command in spec.commands])
    top_flags = _words(spec.flags)
    value_pattern = _case_pattern(_all_value_flags(spec))
    config_pattern = _case_pattern(
        tuple(flag for flag in spec.value_flags if flag in {"-c", "--config"})
    )
    cases = []
    for command in spec.commands:
        words = _command_words(command)
        cases.append(
            f"        {command.name})\n"
            f'            COMPREPLY=( $(compgen -W "{words}" -- "$cur") )\n'
            "            ;;"
        )
    command_cases = "\n".join(cases)
    return f"""# bash completion for vidaa
_vidaa() {{
    local cur prev cmd i
    COMPREPLY=()
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    prev="${{COMP_WORDS[COMP_CWORD-1]}}"

    case "$prev" in
        {config_pattern})
            COMPREPLY=( $(compgen -f -- "$cur") )
            return 0
            ;;
        {value_pattern})
            return 0
            ;;
    esac

    cmd=""
    for ((i = 1; i < COMP_CWORD; i++)); do
        case "${{COMP_WORDS[i]}}" in
            {value_pattern})
                ((i++))
                ;;
            -*)
                ;;
            *)
                cmd="${{COMP_WORDS[i]}}"
                break
                ;;
        esac
    done

    if [[ -z "$cmd" ]]; then
        COMPREPLY=( $(compgen -W "{commands} {top_flags}" -- "$cur") )
        return 0
    fi

    case "$cmd" in
{command_cases}
    esac
}}
complete -o filenames -F _vidaa vidaa
"""


def _zsh(spec: ParserSpec) -> str:
    commands = _words([command.name for command in spec.commands])
    top_flags = _words(spec.flags)
    value_pattern = _case_pattern(_all_value_flags(spec))
    config_pattern = _case_pattern(
        tuple(flag for flag in spec.value_flags if flag in {"-c", "--config"})
    )
    cases = []
    for command in spec.commands:
        words = _command_words(command)
        cases.append(f"        {command.name})\n            candidates=({words})\n            ;;")
    command_cases = "\n".join(cases)
    return f"""#compdef vidaa
# zsh completion for vidaa
_vidaa() {{
    local cur prev cmd i
    local -a candidates
    cur="${{words[CURRENT]}}"
    prev="${{words[CURRENT-1]}}"

    case "$prev" in
        {config_pattern})
            _files
            return
            ;;
        {value_pattern})
            return
            ;;
    esac

    cmd=""
    for ((i = 2; i < CURRENT; i++)); do
        case "${{words[i]}}" in
            {value_pattern})
                ((i++))
                ;;
            -*)
                ;;
            *)
                cmd="${{words[i]}}"
                break
                ;;
        esac
    done

    if [[ -z "$cmd" ]]; then
        candidates=({commands} {top_flags})
        compadd -- $candidates
        return
    fi

    case "$cmd" in
{command_cases}
    esac
    compadd -- $candidates
}}

if (( $+functions[compdef] )); then
    compdef _vidaa vidaa
else
    autoload -Uz compinit
    compinit
    compdef _vidaa vidaa
fi
"""
