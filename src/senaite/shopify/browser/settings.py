# -*- coding: utf-8 -*-
"""Browser view for Shopify settings page."""

from Products.Five import BrowserView
from plone import api
import json
import os
import re
import codecs


class ShopifySettingsView(BrowserView):
    """Settings page for Shopify integration."""

    # So the "Shopify Orders" portal tab is highlighted when this view is shown
    selected_portal_tab = "shopify_orders"

    def _get_data_file_path(self):
        """Return the path to data.js from registry."""
        try:
            registry = api.portal.get_tool("portal_registry")
            value = registry.get("senaite.shopify.data_file_path", None)
            if value and value.strip():
                return value.strip()
        except Exception:
            pass
        return None

    def _get_utils_js_path(self):
        """Return path to shopify-senaite-middleware utils.js if it exists."""
        path = self._get_data_file_path()
        if not path:
            return None
        base = os.path.dirname(path)
        if os.path.basename(base) == "data":
            base = os.path.dirname(base)
        utils_path = os.path.join(base, "utils.js")
        if os.path.isfile(utils_path):
            return utils_path
        return None

    def get_product_mapping(self):
        """Load product name -> analysis profile title mapping from utils.js."""
        utils_path = self._get_utils_js_path()
        if not utils_path:
            return {}
        
        try:
            with codecs.open(utils_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            
            # Find mapping = { ... }; by balancing braces
            start = content.find("mapping")
            if start == -1:
                return {}
            brace = content.find("{", start)
            if brace == -1:
                return {}
            depth = 1
            pos = brace + 1
            end = brace + 1
            in_string = False
            escape = False
            quote = None
            while pos < len(content) and depth > 0:
                c = content[pos]
                if escape:
                    escape = False
                    pos += 1
                    continue
                if c == "\\" and in_string:
                    escape = True
                    pos += 1
                    continue
                if not in_string:
                    if c == '"':
                        in_string = True
                        quote = '"'
                    elif c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                        if depth == 0:
                            end = pos
                            break
                elif c == quote:
                    in_string = False
                pos += 1
            inner = content[brace + 1:end]
            mapping = {}
            for pair in re.finditer(r'"([^"]+)"\s*:\s*"([^"]*)"', inner):
                mapping[pair.group(1)] = pair.group(2)
            return mapping
        except Exception:
            return {}

    def __call__(self):
        # Load current product mapping
        self.product_mapping = self.get_product_mapping()
        # Convert to list of tuples for template
        self.mapping_items = sorted(self.product_mapping.items())
        
        # Highlight the Shopify Orders tab in the main navigation
        self.request.set("portal_tab", "shopify_orders")
        return self.index()
