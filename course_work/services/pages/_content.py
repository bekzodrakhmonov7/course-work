"""The content schema: what stored page HTML may contain."""

import nh3

# Authoritative content schema for stored page HTML. The frontend mirrors it in
# frontend/components/page-content/content-schema.ts, from which both the Tiptap
# editor configuration and the DOMPurify sanitizer are derived; change both.
ALLOWED_HTML_TAGS = {
    "p", "h1", "h2", "h3", "h4", "ul", "ol", "li", "blockquote",
    "pre", "code", "a", "img", "strong", "em", "br", "span", "div",
    "table", "thead", "tbody", "tr", "td", "th",
}
ALLOWED_HTML_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt"},
    "span": {"class"},
    "div": {"class"},
    "code": {"class"},
    "pre": {"class"},
}
ALLOWED_URL_SCHEMES = {"http", "https", "mailto", "attachment"}


def sanitize_html(content: str) -> str:
    """Reduce HTML to the content schema, to prevent stored XSS.

    Strips <script>, <iframe>, event handlers, javascript: URLs and any tag or
    attribute outside the allow-list. It also rewrites what it keeps (every
    link gains rel="noopener noreferrer"), so stored content is rarely
    byte-equal to what the editor sent: compare sanitized with sanitized.
    """
    return nh3.clean(
        content,
        tags=ALLOWED_HTML_TAGS,
        attributes=ALLOWED_HTML_ATTRS,
        url_schemes=ALLOWED_URL_SCHEMES,
    )
