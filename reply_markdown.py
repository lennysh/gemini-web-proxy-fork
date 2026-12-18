"""Convert Gemini's reply DOM to clean Markdown.

The reply container also holds UI widgets (YAML/JSON tree viewer, code block
toolbars, source chips). Only the answer should reach the client.
"""
from bs4 import BeautifulSoup
from markdownify import markdownify as md

_LANG_ALIASES = {"shell": "bash", "sh": "bash"}


def _language(code_block):
    code = code_block.select_one("code[class*=language-]")
    if code:
        for name in code.get("class", []):
            if name.startswith("language-"):
                return _LANG_ALIASES.get(name[len("language-"):], name[len("language-"):])
    label = code_block.select_one(".type-label, .code-block-decoration span")
    return _LANG_ALIASES.get(label.get_text(strip=True).lower(), label.get_text(strip=True).lower()) if label else ""


def _clean_code_blocks(soup):
    for block in soup.find_all("code-block"):
        # The viewer renders the code once per view (tree, message actions, formatted);
        # keep the formatted copy, falling back to the last <pre> with text.
        pres = [pre for pre in block.find_all("pre") if pre.get_text().strip()]
        formatted = [pre for pre in pres if pre.select_one("code.formatted")]
        keep = (formatted or pres or [None])[-1]
        if keep is None:
            block.decompose()
            continue
        language = _language(block)
        code = soup.new_tag("code")
        if language:
            code["class"] = [f"language-{language}"]
        code.string = keep.get_text().rstrip("\n")
        pre = soup.new_tag("pre")
        pre.append(code)
        block.replace_with(pre)


def _drop_source_chips(soup):
    # Inline source chips carry only the publisher name; real citations are <link-block> links, kept.
    for tag in soup.find_all(lambda t: "-" in t.name and "source" in t.name):
        tag.decompose()


def reply_html_to_markdown(html):
    soup = BeautifulSoup(html, "html.parser")
    _clean_code_blocks(soup)
    _drop_source_chips(soup)
    for code in soup.select("pre > code"):
        if code.string and code.string.endswith("\n"):
            code.string = code.string.rstrip("\n")
    return md(str(soup), heading_style="ATX", code_language_callback=lambda el: next(
        (name[len("language-"):] for name in (el.find("code") or el).get("class", [])
         if name.startswith("language-")), ""
    )).strip()
