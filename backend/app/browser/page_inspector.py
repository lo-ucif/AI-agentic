"""Read-only DOM inspection of page info and visible/interactive UI elements."""

from typing import Any

from playwright.sync_api import Page

_INSPECT_DOM_SCRIPT = """
() => {
  const isVisible = (el) => {
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity || '1') === 0) {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };

  const buildSelector = (el) => {
    if (el.id) return `#${CSS.escape(el.id)}`;
    const testId = el.getAttribute('data-testid');
    if (testId) return `[data-testid="${testId}"]`;
    const tag = el.tagName.toLowerCase();
    const name = el.getAttribute('name');
    if (name) return `${tag}[name="${name}"]`;
    const parent = el.parentElement;
    if (!parent) return tag;
    const siblings = Array.from(parent.children).filter(c => c.tagName === el.tagName);
    const idx = siblings.indexOf(el) + 1;
    return siblings.length > 1 ? `${tag}:nth-of-type(${idx})` : tag;
  };

  const getAccessibleName = (el) => {
    const aria = el.getAttribute('aria-label');
    if (aria && aria.trim()) return aria.trim();
    const labelledBy = el.getAttribute('aria-labelledby');
    if (labelledBy) {
      const labelEl = document.getElementById(labelledBy);
      if (labelEl && labelEl.textContent) return labelEl.textContent.trim();
    }
    if (el.id) {
      const forLabel = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (forLabel && forLabel.textContent) return forLabel.textContent.trim();
    }
    const parentLabel = el.closest('label');
    if (parentLabel && parentLabel.textContent) return parentLabel.textContent.trim();
    const alt = el.getAttribute('alt');
    if (alt && alt.trim()) return alt.trim();
    const title = el.getAttribute('title');
    if (title && title.trim()) return title.trim();
    const text = (el.innerText || el.textContent || '').trim();
    return text || null;
  };

  const safeAttributes = (el) => {
    const tag = el.tagName.toLowerCase();
    const inputType = (el.getAttribute('type') || '').toLowerCase();
    const attrs = {};
    const allow = ['id', 'name', 'type', 'role', 'placeholder', 'href', 'alt', 'aria-label', 'method', 'action'];
    for (const key of allow) {
      const val = el.getAttribute(key);
      if (val !== null && val !== '') attrs[key] = val;
    }
    if (el.hasAttribute('required')) attrs.required = true;
    if (el.hasAttribute('disabled')) attrs.disabled = true;
    // Never capture password or token values
    if (tag === 'input' && inputType === 'password') {
      attrs.sensitive = true;
    }
    return attrs;
  };

  const serializeElement = (el, elementType) => {
    const rect = el.getBoundingClientRect();
    return {
      element_type: elementType,
      text_content: ((el.innerText || el.textContent || '').trim() || null),
      accessible_name: getAccessibleName(el),
      html_tag: el.tagName.toLowerCase(),
      selector: buildSelector(el),
      visible: isVisible(el),
      enabled: !el.disabled && el.getAttribute('aria-disabled') !== 'true',
      bounding_box: {
        x: Math.max(0, Math.round(rect.x)),
        y: Math.max(0, Math.round(rect.y)),
        width: Math.max(0, Math.round(rect.width)),
        height: Math.max(0, Math.round(rect.height)),
      },
      attributes: safeAttributes(el),
    };
  };

  const collect = (selector, type) =>
    Array.from(document.querySelectorAll(selector)).slice(0, 50).map(el => serializeElement(el, type));

  return {
    page_dimensions: {
      scroll_width: document.documentElement.scrollWidth || document.body?.scrollWidth || 0,
      scroll_height: document.documentElement.scrollHeight || document.body?.scrollHeight || 0,
    },
    elements: {
      buttons: collect('button, input[type="button"], input[type="submit"], input[type="reset"], [role="button"]', 'button'),
      links: collect('a', 'link'),
      inputs: collect('input:not([type="button"]):not([type="submit"]):not([type="reset"])', 'input'),
      textareas: collect('textarea', 'textarea'),
      selects: collect('select', 'select'),
      forms: collect('form', 'form'),
      images: collect('img', 'image'),
      navigation: collect('nav, [role="navigation"]', 'navigation'),
    },
  };
}
"""


def inspect_page(
    page: Page,
    *,
    load_status: int | None = None,
) -> dict[str, Any]:
    """Extract structured page metadata and UI elements without capturing secrets."""
    viewport = page.viewport_size or {"width": 0, "height": 0}
    dom_data = page.evaluate(_INSPECT_DOM_SCRIPT)

    return {
        "page_info": {
            "url": page.url,
            "title": page.title(),
            "load_status": load_status,
            "viewport": {
                "width": viewport.get("width", 0),
                "height": viewport.get("height", 0),
            },
            "page_dimensions": dom_data["page_dimensions"],
        },
        "elements": dom_data["elements"],
    }
