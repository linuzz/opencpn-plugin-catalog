#!/usr/bin/env python3
"""Monta o catálogo de plugins personalizado do OpenCPN (ocpn-plugins.xml).

Um só catálogo para vários repos de plugin. Cada repo entra como um grupo
--source, com os seus tarballs (da release `latest` e das pre-releases
`pr-<N>`) e a lista dos seus PRs abertos.

O catálogo é refeito do zero a cada execução, a partir dos tarballs de release
(cada um traz o seu metadata.xml), de modo que uma execução de CI cancelada
não perde nada: a próxima reconstrói tudo o que existe nas releases.

Uso:
    make_catalog.py --output ocpn-plugins.xml [--date AAAA-MM-DD] \\
        --source linuzz/rullercompass_pi=navtools_pi --open-prs 3,4 a.tar.gz ... \\
        --source linuzz/lop_pi=lop_pi --open-prs "" b.tar.gz ...
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import os
import pathlib
import re
import sys
import tarfile
import xml.etree.ElementTree as ET

REQUIRED = (
    "name",
    "version",
    "release",
    "api-version",
    "target",
    "target-version",
    "target-arch",
    "tarball-url",
)
VERSION_RE = re.compile(r"^(\d+\.\d+\.\d+)(?:\+pr(\d+)\.(\d+))?$")
DECLARATION_RE = re.compile(r"^\s*<\?xml[^>]*\?>")
ENCODING_RE = re.compile(r"encoding\s*=\s*[\"']([^\"']+)[\"']")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
PREFIX_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class CatalogError(Exception):
    """Erro de entrada: o catálogo não deve ser escrito."""


class Source:
    """Um repo de plugin: de onde vêm os tarballs e como eles se chamam."""

    def __init__(self, repo: str, prefix: str) -> None:
        self.repo = repo
        self.prefix = prefix
        self.open_prs: set[int] | None = None
        self.tarballs: list[str] = []

    @property
    def base_url(self) -> str:
        return f"https://github.com/{self.repo}/releases/download/"


class Entry:
    def __init__(self, path: str, children: list[tuple[str, str]], sha256: str) -> None:
        self.path = path
        self.children = children
        self.sha256 = sha256
        self.fields = dict(children)
        match = VERSION_RE.match(self.fields["version"])
        assert match is not None
        self.pr = int(match.group(2)) if match.group(2) else None
        self.run = int(match.group(3)) if match.group(3) else 0

    @property
    def version(self) -> str:
        return self.fields["version"]

    @property
    def target(self) -> str:
        return self.fields["target"]

    def key(self) -> tuple[str, ...]:
        return tuple(
            self.fields[k] for k in ("name", "version", "release", "target", "target-version")
        )

    def sort_key(self) -> tuple:
        group = (0, 0, 0) if self.pr is None else (1, self.pr, self.run)
        return (self.fields["name"],) + group + (
            self.fields["target"],
            self.fields["target-version"],
            self.fields["target-arch"],
        )


def _find_metadata(tar: tarfile.TarFile, path: str) -> tarfile.TarInfo:
    found = []
    for member in tar.getmembers():
        parts = member.name.replace("\\", "/").split("/")
        if parts and parts[0] == ".":
            parts = parts[1:]
        if member.isfile() and parts[-1:] == ["metadata.xml"] and len(parts) in (1, 2):
            found.append(member)
    if len(found) != 1:
        raise CatalogError(
            f"{path}: esperava exatamente um metadata.xml, achei {len(found)}"
        )
    return found[0]


def _decode_metadata(raw: bytes, path: str) -> str:
    head = raw[:200].decode("ascii", errors="ignore")
    declaration = DECLARATION_RE.match(head)
    encoding = "utf-8"
    if declaration:
        named = ENCODING_RE.search(declaration.group(0))
        if named:
            encoding = named.group(1)
    try:
        text = raw.decode(encoding)
    except (LookupError, UnicodeDecodeError) as exc:
        raise CatalogError(f"{path}: metadata.xml não decodifica como {encoding}: {exc}")
    return DECLARATION_RE.sub("", text, count=1)


def read_entry(path: str | os.PathLike[str], source: Source) -> Entry:
    path = os.fspath(path)
    file_name = os.path.basename(path)
    try:
        with tarfile.open(path, "r:*") as tar:
            member = _find_metadata(tar, path)
            handle = tar.extractfile(member)
            raw = handle.read() if handle else b""
    except (tarfile.TarError, OSError) as exc:
        raise CatalogError(f"{path}: tarball ilegível: {exc}")
    text = _decode_metadata(raw, path)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise CatalogError(f"{path}: metadata.xml inválido: {exc}")
    if root.tag != "plugin":
        raise CatalogError(f"{path}: a raiz do metadata.xml deve ser <plugin>")
    fields = {child.tag: (child.text or "").strip() for child in root}
    for tag in REQUIRED:
        if not fields.get(tag):
            raise CatalogError(f"{path}: falta <{tag}> ou está vazio")
    match = VERSION_RE.match(fields["version"])
    if not match:
        raise CatalogError(f"{path}: versão inválida: {fields['version']!r}")
    base, pr, run = match.groups()
    if "+" in file_name:
        raise CatalogError(f"{path}: o nome do arquivo não pode conter '+'")
    suffix_pattern = re.escape(f".pr{pr}.{run}") if pr is not None else r"(?:\.b\d+)?"
    name_re = re.compile(
        "^"
        + re.escape(source.prefix + "-" + base)
        + "("
        + suffix_pattern
        + ")_"
        + re.escape(f"{fields['target']}-{fields['target-version']}-{fields['target-arch']}")
        + r"\.tar\.gz$"
    )
    if not name_re.match(file_name):
        raise CatalogError(
            f"{path}: nome do arquivo não bate com o metadata "
            f"({source.prefix}, versão {fields['version']}, {fields['target']}-"
            f"{fields['target-version']}-{fields['target-arch']})"
        )
    url = fields["tarball-url"]
    if not url.startswith(source.base_url):
        raise CatalogError(f"{path}: tarball-url deve começar com {source.base_url}")
    if url.rsplit("/", 1)[-1] != file_name:
        raise CatalogError(f"{path}: o fim do tarball-url não é {file_name}")
    digest = hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()
    children = [(child.tag, (child.text or "").strip()) for child in root]
    children = [(tag, text) for tag, text in children if tag != "target-checksum"]
    return Entry(path, children, digest)


def build_catalog(entries: list[Entry], date: str) -> bytes:
    if not entries:
        raise CatalogError("nenhuma entrada para o catálogo")
    seen: dict[tuple[str, ...], str] = {}
    for entry in entries:
        key = entry.key()
        if key in seen:
            raise CatalogError(
                f"entrada duplicada {key}: {seen[key]} e {entry.path}"
            )
        seen[key] = entry.path
    root = ET.Element("plugins")
    ET.SubElement(root, "version").text = "0.0.1"
    ET.SubElement(root, "date").text = date
    for entry in sorted(entries, key=Entry.sort_key):
        plugin = ET.SubElement(root, "plugin", {"version": "1"})
        for tag, text in entry.children:
            ET.SubElement(plugin, tag).text = text
        ET.SubElement(plugin, "target-checksum").text = f"sha256:{entry.sha256}"
    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n").encode("utf-8")


def _parse_open_prs(value: str) -> set[int]:
    numbers = set()
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise CatalogError(f"--open-prs inválido: {part!r}")
        numbers.add(int(part))
    return numbers


def _parse_source(spec: str) -> Source:
    repo, sep, prefix = spec.partition("=")
    if not sep or not REPO_RE.match(repo) or not PREFIX_RE.match(prefix):
        raise CatalogError(f"--source inválido: {spec!r} (esperava dono/repo=prefixo)")
    return Source(repo, prefix)


def parse_args(argv: list[str]) -> tuple[argparse.Namespace, list[Source]]:
    """Separa as opções globais dos grupos --source.

    Cada grupo vai de um --source até o próximo e aceita --open-prs e
    os caminhos dos tarballs daquele repo.
    """
    starts = [i for i, arg in enumerate(argv) if arg == "--source"]
    if not starts:
        raise CatalogError("falta pelo menos um --source")
    head = argv[: starts[0]]
    parser = argparse.ArgumentParser(prog="make_catalog.py", description="Monta o ocpn-plugins.xml")
    parser.add_argument("--output", required=True)
    parser.add_argument("--date")
    args = parser.parse_args(head)
    group = argparse.ArgumentParser(prog="make_catalog.py --source", add_help=False)
    group.add_argument("--open-prs", default=None)
    group.add_argument("tarballs", nargs="*", metavar="TARBALL")
    sources: list[Source] = []
    bounds = starts[1:] + [len(argv)]
    for start, end in zip(starts, bounds):
        chunk = argv[start + 1 : end]
        if not chunk:
            raise CatalogError("--source sem valor")
        source = _parse_source(chunk[0])
        if any(s.repo == source.repo for s in sources):
            raise CatalogError(f"--source repetido: {source.repo}")
        parsed = group.parse_args(chunk[1:])
        if parsed.open_prs is not None:
            source.open_prs = _parse_open_prs(parsed.open_prs)
        source.tarballs = list(parsed.tarballs)
        sources.append(source)
    return args, sources


def collect(sources: list[Source]) -> list[Entry]:
    entries: list[Entry] = []
    for source in sources:
        if not source.tarballs:
            print(f"aviso: {source.repo}: nenhum tarball; repo fora do catálogo", file=sys.stderr)
            continue
        for path in source.tarballs:
            entry = read_entry(path, source)
            if (
                source.open_prs is not None
                and entry.pr is not None
                and entry.pr not in source.open_prs
            ):
                print(
                    f"descartado: {source.repo} {entry.version} ({entry.target}), "
                    f"PR #{entry.pr} fechado"
                )
                continue
            entries.append(entry)
    return entries


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        args, sources = parse_args(argv)
        date = args.date or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            raise CatalogError(f"--date inválida: {date!r}")
        entries = collect(sources)
        data = build_catalog(entries, date)
        tmp = args.output + ".tmp"
        try:
            with open(tmp, "wb") as handle:
                handle.write(data)
            os.replace(tmp, args.output)
        except OSError as exc:
            raise CatalogError(f"não consegui gravar {args.output}: {exc}")
    except CatalogError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    for entry in sorted(entries, key=Entry.sort_key):
        print(f"{entry.fields['name']} {entry.version} {entry.target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
