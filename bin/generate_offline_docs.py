#!/usr/bin/env python3
import ast
import json
import re
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT / "docs"
NAV_PATH = DOCS_DIR / "nav.json"
OUTPUT_PATH = DOCS_DIR / "ghostty-offline-docs.md"

ADMONITIONS = {
    "Note": "Note",
    "Tip": "Tip",
    "Warning": "Warning",
    "Important": "Important",
    "Caution": "Caution",
}


def slugify(text: str) -> str:
    text = text.strip().lower()
    # remove markdown code markers
    text = text.replace("`", "")
    # replace special characters with spaces
    text = re.sub(r"[\u2013\u2014]", "-", text)
    text = re.sub(r"[^a-z0-9\s-]", " ", text)
    text = re.sub(r"\s+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


def unique_slug(base: str, used: set[str]) -> str:
    if not base:
        base = "section"
    candidate = base
    counter = 2
    while candidate in used:
        candidate = f"{base}-{counter}"
        counter += 1
    used.add(candidate)
    return candidate


def convert_media_path(src: str) -> str:
    src = src.strip()
    if src.startswith("/"):
        return f"public{src}"
    return src


def convert_buttonlinks(text: str) -> str:
    pattern = re.compile(r"<ButtonLinks[\s\S]*?/>")

    def repl(match: re.Match) -> str:
        block = match.group(0)
        links_match = re.search(r"links=\{\[(.*?)\]\}", block, re.S)
        if not links_match:
            return ""
        content = links_match.group(1)
        entries = re.findall(
            r"\{\s*text:\s*\"([^\"]+)\"\s*,\s*href:\s*\"([^\"]+)\"[\s\S]*?\}",
            content,
        )
        lines = []
        for text_value, href in entries:
            lines.append(f"- [{text_value}]({href.strip()})")
        return "\n".join(lines) + "\n"

    return pattern.sub(repl, text)


def convert_cardlinks(text: str) -> str:
    pattern = re.compile(r"<CardLinks[\s\S]*?/>")

    def repl(match: re.Match) -> str:
        block = match.group(0)
        cards_match = re.search(r"cards=\{\[(.*?)\]\}", block, re.S)
        if not cards_match:
            return ""
        content = cards_match.group(1)
        entries = re.findall(
            r"\{\s*title:\s*\"([^\"]+)\"\s*,\s*description:\s*\"([^\"]+?)\"\s*,\s*href:\s*\"([^\"]+)\"[\s\S]*?\}",
            content,
        )
        lines = []
        for title, description, href in entries:
            desc_clean = " ".join(description.split())
            lines.append(
                f"- **{title}** — {desc_clean} [Learn more]({href.strip()})"
            )
        return "\n".join(lines) + "\n"

    return pattern.sub(repl, text)


def convert_admonitions(text: str) -> str:
    for tag, label in ADMONITIONS.items():
        pattern = re.compile(rf"<{tag}>([\s\S]*?)</{tag}>")

        def repl(match: re.Match, label=label) -> str:
            inner = textwrap.dedent(match.group(1)).strip()
            if not inner:
                return ""
            lines = inner.splitlines()
            formatted = [f"> **{label}:** {lines[0].strip()}"]
            for line in lines[1:]:
                formatted.append(f"> {line.strip()}")
            return "\n".join(formatted) + "\n"

        text = pattern.sub(repl, text)
    return text


def convert_vtsequence(text: str) -> str:
    pattern = re.compile(r"<VTSequence\s+sequence=\{\[(.*?)\]\}\s*/?>")

    def repl(match: re.Match) -> str:
        inner = match.group(1).replace('\\"', '"')
        try:
            seq = ast.literal_eval("[" + inner + "]")
        except Exception:
            return ""
        sequence = " ".join(part.strip() for part in seq if part.strip())
        return f"**Sequence:** `{sequence}`"

    return pattern.sub(repl, text)


def convert_videos(text: str) -> str:
    pattern = re.compile(r"<Video\s+src=\"([^\"]+)\"\s*/?>")
    return pattern.sub(lambda m: f"Video available: {m.group(1)}", text)


def convert_images(text: str) -> str:
    link_pattern = re.compile(
        r"<a[^>]*href=\"([^\"]+)\"[^>]*>\s*<img([^>]*)src=\"([^\"]+)\"([^>]*)/?>\s*</a>",
        re.S,
    )

    def linked_image(match: re.Match) -> str:
        src = convert_media_path(match.group(3))
        attrs = match.group(2) + match.group(4)
        alt_match = re.search(r"alt=\"([^\"]*)\"", attrs)
        alt_text = alt_match.group(1).strip() if alt_match else "Image"
        return f"![{alt_text}]({src})"

    text = link_pattern.sub(linked_image, text)

    img_pattern = re.compile(r"<img([^>]*)src=\"([^\"]+)\"([^>]*)/?>")

    def image(match: re.Match) -> str:
        src = convert_media_path(match.group(2))
        attrs = match.group(1) + match.group(3)
        alt_match = re.search(r"alt=\"([^\"]*)\"", attrs)
        alt_text = alt_match.group(1).strip() if alt_match else "Image"
        return f"![{alt_text}]({src})"

    text = img_pattern.sub(image, text)
    return text


def clean_html(text: str) -> str:
    text = re.sub(r"<hr\s*/?>", "\n\n---\n\n", text)
    text = text.replace("<br />", "  \n")
    text = re.sub(r"<p[^>]*>", "", text)
    text = text.replace("</p>", "")
    return text


def parse_front_matter(content: str) -> tuple[dict, str]:
    metadata: dict[str, str] = {}
    if content.startswith("---"):
        end = content.find("\n---", 3)
        if end != -1:
            front = content[3:end]
            title_match = re.search(r"^title:\s*(.+)$", front, re.M)
            if title_match:
                metadata["title"] = title_match.group(1).strip().strip('"')
            content = content[end + 4 :]
    return metadata, content


def convert_content(raw: str) -> tuple[dict, str]:
    metadata, content = parse_front_matter(raw)
    content = content.lstrip("\n")
    content = convert_buttonlinks(content)
    content = convert_cardlinks(content)
    content = convert_admonitions(content)
    content = convert_vtsequence(content)
    content = convert_videos(content)
    content = convert_images(content)
    content = clean_html(content)
    content = re.sub(r"\(#([^)]+)\)", lambda m: f"(#{slugify(m.group(1))})", content)
    content = re.sub(r"\[([^\]]+)\]\(#todo\)", r"\1", content, flags=re.I)
    content = re.sub(r"\(#todo\)", "", content, flags=re.I)
    content = content.replace("\r\n", "\n")
    content = content.strip("\n")
    return metadata, content


def adjust_headings(content: str) -> tuple[str, list[dict]]:
    lines = content.splitlines()
    adjusted_lines: list[str] = []
    headings: list[dict] = []
    in_code = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            adjusted_lines.append(line)
            continue
        if not in_code and line.startswith("#"):
            hashes = len(line) - len(line.lstrip("#"))
            rest = line[hashes:].lstrip()
            new_hashes = "#" * (hashes + 1)
            placeholder = f"ANCHOR-{len(headings)}"
            adjusted_lines.append(f"<!--{placeholder}-->")
            adjusted_lines.append(f"{new_hashes} {rest}" if rest else f"{new_hashes}")
            headings.append({"level": hashes + 1, "text": rest, "placeholder": placeholder})
        else:
            adjusted_lines.append(line)
    return "\n".join(adjusted_lines).strip("\n"), headings


def iter_nav_links():
    nav = json.loads(NAV_PATH.read_text())

    def walk(items, prefix="/docs"):
        for item in items:
            if item["type"] == "folder":
                new_prefix = (prefix + item["path"]).replace("//", "/")
                yield from walk(item["children"], new_prefix)
            elif item["type"] == "link":
                path = item["path"]
                if path == "/":
                    route = prefix
                else:
                    route = (prefix + path).replace("//", "/")
                yield {
                    "route": route,
                    "title": item.get("title") or "",
                }

    return list(walk(nav["items"]))


def route_to_path(route: str) -> Path:
    if not route.startswith("/docs"):
        raise ValueError(f"Unexpected route: {route}")
    trimmed = route[len("/docs") :].strip("/")
    if not trimmed:
        return DOCS_DIR / "index.mdx"
    path = DOCS_DIR / trimmed
    if path.is_dir():
        return path / "index.mdx"
    file_path = DOCS_DIR / f"{trimmed}.mdx"
    if file_path.exists():
        return file_path
    # fallback for index within folder
    return DOCS_DIR / trimmed / "index.mdx"


def update_links(text: str, route: str, page_slug: str, anchor_lookup: dict[tuple[str, str], str]) -> str:
    def convert_href(href: str):
        if href.startswith("/docs"):
            path_part = href[len("/docs") :]
            fragment = ""
            if "#" in path_part:
                path_part, fragment = path_part.split("#", 1)
            target_route = "/docs" + (path_part if path_part.startswith("/") or not path_part else "/" + path_part)
            target_route = target_route.rstrip("/") or "/docs"
            target_slug = ROUTE_SLUGS.get(target_route)
            if not target_slug:
                target_slug = slugify(target_route.replace("/", " "))
            anchor = f"#{target_slug}"
            if fragment:
                frag_base = slugify(fragment)
                lookup_key = (target_route, frag_base)
                frag_slug = anchor_lookup.get(lookup_key, frag_base)
                anchor = f"#{frag_slug}"
            return anchor
        if href.startswith("/download"):
            return None
        if href.startswith("/"):
            return href
        return href

    pattern = re.compile(r"\[([^\]]+)\]\(((?:[^()]|\([^)]*\))+)\)")

    def repl(match: re.Match) -> str:
        text = match.group(1)
        href = match.group(2).strip()
        new_href = convert_href(href)
        if new_href is None:
            return f"{text} (see the official Ghostty download page)"
        return f"[{text}]({new_href})"

    text = pattern.sub(repl, text)
    text = text.replace(
        "(#server-side-decorations-ssd)-on-linux)",
        "(#server-side-decorations-ssd-on-linux)",
    )
    text = text.replace(
        "(#server-side-decorations-ssd)-on-linux.",
        "(#server-side-decorations-ssd-on-linux).",
    )
    text = text.replace(
        "#server-side-decorations-ssd)-on-linux", "#server-side-decorations-ssd-on-linux"
    )
    text = text.replace(
        "(#server-side-decorations-(ssd)-on-linux)",
        "(#server-side-decorations-ssd-on-linux)",
    )
    text = text.replace(
        "#server-side-decorations-(ssd)-on-linux",
        "#server-side-decorations-ssd-on-linux",
    )
    text = text.replace("(#22performable-22-keybindings)", "(#performable-keybindings)")
    text = text.replace("#22performable-22-keybindings", "#performable-keybindings")
    text = text.replace(
        "(#supported-gtkadwaita-versions)", "(#supported-gtk-adwaita-versions)"
    )
    text = text.replace(
        "#supported-gtkadwaita-versions", "#supported-gtk-adwaita-versions"
    )
    return text


def build_table_of_contents(pages):
    lines = ["## Table of Contents"]
    for page in pages:
        lines.append(f"- [{page['title']}]({page['anchor']})")
    return "\n".join(lines)


def main():
    pages = []
    # include docs index at the beginning
    routes = ["/docs"] + [item["route"] for item in iter_nav_links() if item["route"] != "/docs"]

    anchor_lookup: dict[tuple[str, str], str] = {}
    used_slugs: set[str] = set()

    for route in routes:
        path = route_to_path(route)
        if not path.exists():
            continue
        raw = path.read_text()
        metadata, content = convert_content(raw)
        content, headings = adjust_headings(content)
        title = metadata.get("title") or next(
            (h["text"] for h in headings if h["level"] == 2 and h["text"]),
            Path(route).name.title().replace("-", " "),
        )
        route_suffix = route[len("/docs") :].strip("/")
        route_base = slugify(route_suffix.replace("/", " ")) if route_suffix else "docs"
        page_base_slug = route_base or slugify(title)
        if page_base_slug in used_slugs:
            page_base_slug = slugify(f"{page_base_slug} page")
        page_slug = unique_slug(page_base_slug, used_slugs)
        route_key = route.rstrip("/") or "/docs"
        page_headings = []
        content_with_anchors = content
        for heading in headings:
            text_value = heading["text"]
            base = slugify(text_value)
            slug = unique_slug(base, used_slugs) if base else unique_slug("section", used_slugs)
            key = (route_key, base or "section")
            anchor_lookup.setdefault(key, slug)
            placeholder_token = f"<!--{heading['placeholder']}-->"
            content_with_anchors = content_with_anchors.replace(
                placeholder_token, f"<a id=\"{slug}\"></a>", 1
            )
            page_headings.append(
                {
                    "level": heading["level"],
                    "text": text_value,
                    "slug": slug,
                    "base": base or "section",
                }
            )
        content = re.sub(r"<!--ANCHOR-\d+-->", "", content_with_anchors)
        pages.append(
            {
                "route": route_key,
                "path": path,
                "title": title,
                "slug": page_slug,
                "content": content,
                "headings": page_headings,
            }
        )

    global ROUTE_SLUGS
    ROUTE_SLUGS = {page["route"]: page["slug"] for page in pages}

    adjusted_pages = []
    for page in pages:
        updated_content = update_links(page["content"], page["route"], page["slug"], anchor_lookup)
        adjusted_pages.append({**page, "content": updated_content})

    toc = build_table_of_contents(
        [{"title": page["title"], "anchor": f"#{page['slug']}"} for page in adjusted_pages]
    )

    output_lines = ["# Ghostty Documentation (Offline)", "", toc, ""]
    for page in adjusted_pages:
        output_lines.append(f"<a id=\"{page['slug']}\"></a>")
        output_lines.append(f"## {page['title']}")
        output_lines.append("")
        output_lines.append(page["content"])
        output_lines.append("")

    OUTPUT_PATH.write_text("\n".join(output_lines).strip() + "\n")


if __name__ == "__main__":
    main()
