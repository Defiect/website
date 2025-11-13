#!/usr/bin/env python3
import ast
import json
import re
import textwrap
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Dict, List, Tuple

DOC_ROOT = Path("docs")
OUTPUT = Path("ghostty-docs.md")
NAV_PATH = DOC_ROOT / "nav.json"


@dataclass
class Page:
    canonical_path: str
    file_path: Path
    title: str = ""
    content: str = ""
    page_anchor: str = ""
    heading_map: Dict[str, str] = field(default_factory=dict)


def load_nav_items():
    data = json.loads(NAV_PATH.read_text())
    return data.get("items", [])


def collect_pages(nav_items) -> List[str]:
    pages: List[str] = []

    def recurse(items, segments: Tuple[str, ...]):
        for item in items:
            item_type = item.get("type")
            if item_type == "folder":
                seg = item.get("path", "").strip("/")
                new_segments = segments
                if seg:
                    new_segments = segments + (seg,)
                recurse(item.get("children", []), new_segments)
            elif item_type == "link":
                seg = item.get("path", "").strip("/")
                target_segments = list(segments)
                if seg:
                    target_segments.append(seg)
                if seg:
                    canonical = "/".join(target_segments)
                else:
                    canonical = "/".join(segments + ("index",)) if segments else "index"
                if canonical.endswith("/"):
                    canonical = canonical[:-1]
                if canonical.endswith(".mdx"):
                    canonical = canonical[:-4]
                if canonical and canonical.endswith("/index"):
                    canonical = canonical
                elif canonical == "":
                    canonical = "index"
                pages.append(canonical)
            else:
                continue

    recurse(nav_items, tuple())

    seen = set()
    ordered = []
    for item in pages:
        if item not in seen:
            ordered.append(item)
            seen.add(item)
    return ordered


def slugify(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[`*_~]", "", text)
    text = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1", text)
    text = re.sub(r"&[a-z]+;", "", text)
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"\s+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


def remove_front_matter(text: str):
    if text.startswith("---"):
        match = re.search(r"^---\n(.*?)\n---\n", text, re.S)
        if match:
            fm_text = match.group(1)
            rest = text[match.end():]
            meta = {}
            for line in fm_text.splitlines():
                if not line.strip():
                    continue
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip()] = value.strip().strip('"')
            return meta, rest
    return {}, text


BLOCK_COMPONENTS = {
    "Note": "Note",
    "Tip": "Tip",
    "Important": "Important",
    "Warning": "Warning",
    "Caution": "Caution",
}


def replace_block_components(text: str) -> str:
    for tag, label in BLOCK_COMPONENTS.items():
        pattern = re.compile(fr"<{tag}>(.*?)</{tag}>", re.S)

        def repl(match):
            inner = textwrap.dedent(match.group(1)).strip()
            if not inner:
                return ""
            lines = inner.splitlines()
            if not lines:
                return ""
            first = lines[0].strip()
            rest = [line.strip() for line in lines[1:]]
            output = [f"> **{label}:** {first}"]
            for line in rest:
                output.append(f"> {line}")
            return "\n".join(output)

        text = pattern.sub(repl, text)
    return text


def parse_object_array(text: str):
    items: List[Dict[str, str]] = []
    for match in re.finditer(r"\{(.*?)\}", text, re.S):
        obj_text = match.group(1)
        data: Dict[str, str] = {}
        for key, value in re.findall(r"([a-zA-Z0-9_]+)\s*:\s*\"(.*?)\"", obj_text, re.S):
            data[key] = value.replace('\\"', '"').strip()
        if data:
            items.append(data)
    return items


def format_internal_href(href: str, current_page: 'Page', pages_by_alias: Dict[str, 'Page']):
    original = href
    if href.startswith("/docs"):
        relative = href[len("/docs"):]
        if relative.startswith("/"):
            relative = relative[1:]
    else:
        relative = href

    fragment = ""
    if "#" in relative:
        relative, fragment = relative.split("#", 1)

    relative = relative.strip()
    if relative.endswith(".mdx"):
        relative = relative[:-4]
    if relative.endswith("/"):
        relative = relative[:-1]

    if relative == "":
        canonical = "index"
    else:
        canonical = relative

    if not href.startswith("/docs") and not href.startswith("http") and not href.startswith("#") and not href.startswith("/"):
        current_parts = PurePosixPath(current_page.canonical_path)
        base = current_parts.parent
        target = base.joinpath(canonical)
        parts: List[str] = []
        for part in target.parts:
            if part in ("", "."):
                continue
            if part == "..":
                if parts:
                    parts.pop()
            else:
                parts.append(part)
        canonical = "/".join(parts)
        if not canonical:
            canonical = "index"

    if canonical.endswith("/index"):
        canonical = canonical

    aliases = [canonical]
    if canonical.endswith("/index"):
        aliases.append(canonical[:-6])
    elif canonical == "index":
        aliases.append("")

    target_page = None
    for alias in aliases:
        if alias in pages_by_alias:
            target_page = pages_by_alias[alias]
            break

    if not target_page:
        return original, False

    if fragment:
        frag_key = fragment
        final_fragment = target_page.heading_map.get(frag_key, frag_key)
        return f"#{target_page.page_anchor}-{final_fragment}", True
    return f"#{target_page.page_anchor}", True


def replace_cardlinks(text: str, current_page: Page, pages_by_alias: Dict[str, Page]) -> str:
    pattern = re.compile(r"<CardLinks\s+cards=\{\[(.*?)\]\}\s*/>", re.S)

    def repl(match):
        items = parse_object_array(match.group(1))
        lines = []
        for item in items:
            title = item.get('title', '').strip()
            desc = item.get('description', '').strip()
            href = item.get('href', '').strip()
            if href:
                new_href, ok = format_internal_href(href, current_page, pages_by_alias)
                if ok and new_href.startswith('#'):
                    link = f"[{title}]({new_href})" if title else new_href
                elif href.startswith('http'):
                    link = f"[{title}]({href})" if title else href
                else:
                    link = title or href
            else:
                link = title
            if desc:
                lines.append(f"- {link} — {desc}")
            else:
                lines.append(f"- {link}")
        return "\n".join(lines)

    return pattern.sub(repl, text)


def replace_buttonlinks(text: str, current_page: Page, pages_by_alias: Dict[str, Page]) -> str:
    pattern = re.compile(r"<ButtonLinks.*?links=\{\[(.*?)\]\}.*?/>", re.S)

    def repl(match):
        items = parse_object_array(match.group(1))
        lines = []
        for item in items:
            label = item.get('text', '').strip()
            href = item.get('href', '').strip()
            if href:
                new_href, ok = format_internal_href(href, current_page, pages_by_alias)
                if ok and new_href.startswith('#'):
                    link = f"[{label}]({new_href})" if label else new_href
                elif href.startswith('http'):
                    link = f"[{label}]({href})" if label else href
                elif href.startswith('/'):
                    link = f"{label} (see https://ghostty.org{href})" if label else f"https://ghostty.org{href}"
                else:
                    link = f"{label} (see {href})" if label else href
            else:
                link = label
            if link:
                lines.append(f"- {link}")
        return "\n".join(lines)

    return pattern.sub(repl, text)


def replace_vt_sequence(text: str) -> str:
    array_pattern = re.compile(r"<VTSequence\s+sequence=\{\[(.*?)\]\}\s*/>")
    simple_pattern = re.compile(r"<VTSequence\s+sequence=\"(.*?)\"\s*/>")

    def repl_array(match):
        seq_text = match.group(1)
        try:
            sequence = ast.literal_eval("[" + seq_text + "]")
            seq_str = " ".join(sequence)
        except Exception:
            seq_str = seq_text.replace("\"", "\"")
        return f"**Sequence:** `{seq_str}`"

    def repl_simple(match):
        seq_text = match.group(1)
        return f"**Sequence:** `{seq_text}`"

    text = array_pattern.sub(repl_array, text)
    text = simple_pattern.sub(repl_simple, text)
    return text


def replace_video(text: str) -> str:
    pattern = re.compile(r"<Video\s+src=\"(.*?)\"\s*/>")

    def repl(match):
        url = match.group(1)
        return f"Video: {url}"

    return pattern.sub(repl, text)


def convert_headings(page: Page, text: str) -> str:
    lines = text.splitlines()
    result_lines: List[str] = []
    slug_counts: Dict[str, int] = defaultdict(int)

    for line in lines:
        match = re.match(r"^(#{1,6})\s+(.*)$", line)
        if not match:
            result_lines.append(line)
            continue

        level = len(match.group(1)) + 1
        if level > 6:
            level = 6
        heading_text = match.group(2).strip()
        base_slug = slugify(heading_text)
        slug_counts[base_slug] += 1
        count = slug_counts[base_slug]
        final_slug = base_slug if count == 1 else f"{base_slug}-{count}"
        page.heading_map.setdefault(base_slug, final_slug)
        page.heading_map.setdefault(final_slug, final_slug)

        anchor_id = f"{page.page_anchor}-{final_slug}" if final_slug else page.page_anchor
        if anchor_id:
            result_lines.append(f"<a id=\"{anchor_id}\"></a>")

        result_lines.append(f"{'#' * level} {heading_text}")

    return "\n".join(result_lines)


def adjust_links(page: Page, text: str, pages_by_alias: Dict[str, Page]) -> str:
    pattern = re.compile(r"\[(?P<text>[^\]]+)\]\((?P<href>[^)]+)\)")

    def repl(match):
        href = match.group('href')
        if href.startswith('#'):
            fragment = href[1:]
            if fragment in page.heading_map:
                final_fragment = page.heading_map.get(fragment, fragment)
                return f"[{match.group('text')}](#{page.page_anchor}-{final_fragment})"
            return match.group(0)
        if href.startswith('/docs') or (not re.match(r"^[a-z]+://", href) and not href.startswith('mailto:') and not href.startswith('#') and not href.startswith('/')):
            new_href, ok = format_internal_href(href, page, pages_by_alias)
            if ok:
                return f"[{match.group('text')}]({new_href})"
        return match.group(0)

    return pattern.sub(repl, text)


def normalize_whitespace(text: str) -> str:
    text = text.replace('<hr />', '---')
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def load_page(canonical_path: str) -> Page:
    if canonical_path == "index":
        file_path = DOC_ROOT / "index.mdx"
    else:
        parts = canonical_path.split('/')
        if parts[-1] == "index":
            file_path = DOC_ROOT.joinpath(*parts).with_suffix('.mdx')
        else:
            file_path = DOC_ROOT.joinpath(*parts).with_suffix('.mdx')
    if not file_path.exists():
        alt = DOC_ROOT.joinpath(*(canonical_path.split('/')))
        file_path = alt / "index.mdx"
    return Page(canonical_path=canonical_path, file_path=file_path)


def generate_pages(order: List[str]) -> List[Page]:
    pages: List[Page] = []
    for canonical in order:
        canonical = canonical or "index"
        page = load_page(canonical)
        pages.append(page)
    return pages


def build_pages(pages: List[Page]):
    pages_by_alias: Dict[str, Page] = {}
    for page in pages:
        text = page.file_path.read_text()
        meta, body = remove_front_matter(text)
        page.title = meta.get('title', '') or meta.get('name', '') or page.file_path.stem.replace('-', ' ').title()
        page.page_anchor = slugify(page.title) or slugify(page.canonical_path.replace('/', ' ')) or 'section'
        pages_by_alias[page.canonical_path] = page
        if page.canonical_path.endswith('/index'):
            pages_by_alias[page.canonical_path[:-6]] = page
        if page.canonical_path == 'index':
            pages_by_alias[''] = page
        body = replace_block_components(body)
        page.content = body

    for page in pages:
        pages_by_alias.setdefault(page.canonical_path, page)
        if page.canonical_path.endswith('/index'):
            pages_by_alias.setdefault(page.canonical_path[:-6], page)
        if page.canonical_path == 'index':
            pages_by_alias.setdefault('', page)

    for page in pages:
        body = page.content
        body = replace_cardlinks(body, page, pages_by_alias)
        body = replace_buttonlinks(body, page, pages_by_alias)
        body = replace_vt_sequence(body)
        body = replace_video(body)
        body = convert_headings(page, body)
        body = adjust_links(page, body, pages_by_alias)
        page.content = normalize_whitespace(body)


def build_table_of_contents(pages: List[Page]) -> str:
    lines = ["## Table of Contents"]
    for page in pages:
        lines.append(f"- [{page.title}](#{page.page_anchor})")
    return "\n".join(lines)


def render_pages(pages: List[Page]) -> str:
    parts = ["# Ghostty Documentation", ""]
    parts.append(build_table_of_contents(pages))
    parts.append("")
    for page in pages:
        parts.append(f"<a id=\"{page.page_anchor}\"></a>")
        parts.append(f"## {page.title}")
        parts.append("")
        parts.append(page.content)
        parts.append("")
    return "\n".join(parts).strip() + "\n"


def main():
    nav_items = load_nav_items()
    order = collect_pages(nav_items)
    if "index" not in order:
        order.insert(0, "index")
    else:
        order = [item for item in order if item != "index"]
        order.insert(0, "index")
    pages = generate_pages(order)
    build_pages(pages)
    output = render_pages(pages)
    OUTPUT.write_text(output)


if __name__ == "__main__":
    main()
