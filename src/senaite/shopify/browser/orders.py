# -*- coding: utf-8 -*-
"""Browser view to list Shopify orders inside SENAITE."""

from Products.Five import BrowserView
from plone import api
import json
import os
import codecs

try:
    import requests
except ImportError:  # pragma: no cover - handled via setup.py dependency
    requests = None


DEFAULT_MIDDLEWARE_URL = "http://localhost:3000"


class ShopifyOrdersView(BrowserView):
    """Renders a paginated list of Shopify orders.

    Data is read from the shopify-senaite-middleware data.js file (when path is
    configured) or fetched from the middleware HTTP API otherwise.
    """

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

    def _get_middleware_url(self):
        """Return the base URL of the Shopify middleware."""
        try:
            registry = api.portal.get_tool("portal_registry")
            value = registry.get("senaite.shopify.middleware_url", None)
            if value and value.strip():
                return value.strip()
        except Exception:
            pass
        return DEFAULT_MIDDLEWARE_URL

    def _read_orders_from_datajs(self, page, page_size):
        """Read and parse data.js, return paginated orders."""
        path = self._get_data_file_path()
        if not path or not os.path.isfile(path):
            return None

        try:
            # Python 2 compatible file reading
            with codecs.open(path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()

            # Strip module.exports = and trailing semicolon, parse as JSON
            content = content.replace("module.exports =", "").strip().rstrip(";")
            data = json.loads(content)

            orders = data.get("orders", [])
            if not isinstance(orders, list):
                orders = []

            # Sort by created_at descending (newest first); fallback to order_number
            def _order_sort_key(o):
                created = o.get("created_at") or o.get("order_created_at") or ""
                num = o.get("order_number") or o.get("id") or 0
                try:
                    num = int(num)
                except (TypeError, ValueError):
                    num = 0
                return (created, -num)

            orders = sorted(orders, key=_order_sort_key, reverse=True)

            total = len(orders)
            start = (page - 1) * page_size
            end = start + page_size
            items = orders[start:end]

            return {
                "items": items,
                "total": total,
                "page": page,
                "pageSize": page_size,
            }
        except (IOError, OSError, ValueError, TypeError) as e:
            # Log and fall back to HTTP
            try:
                import logging
                logging.getLogger("senaite.shopify").warning(
                    "Failed to read data.js: %s", str(e)
                )
            except Exception:
                pass
            return None

    def _fetch_orders_via_http(self, page, page_size):
        """Fetch paginated orders from the middleware API."""
        if requests is None:
            return {
                "items": [],
                "total": 0,
                "page": page,
                "pageSize": page_size,
            }

        base_url = self._get_middleware_url().rstrip("/")
        url = "{0}/orders".format(base_url)

        try:
            resp = requests.get(
                url,
                params={"page": page, "page_size": page_size},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            data = {
                "items": [],
                "total": 0,
                "page": page,
                "pageSize": page_size,
            }

        items = data.get("items", [])
        if isinstance(items, list) and len(items) > 0:
            def _order_sort_key(o):
                created = o.get("created_at") or o.get("order_created_at") or ""
                num = o.get("order_number") or o.get("id") or 0
                try:
                    num = int(num)
                except (TypeError, ValueError):
                    num = 0
                return (created, -num)
            data["items"] = sorted(items, key=_order_sort_key, reverse=True)
        data.setdefault("items", [])
        data.setdefault("total", 0)
        data.setdefault("page", page)
        data.setdefault("pageSize", page_size)
        return data

    def _fetch_orders(self, page, page_size):
        """Fetch orders: prefer data.js file, fall back to HTTP API."""
        result = self._read_orders_from_datajs(page, page_size)
        if result is not None:
            return result
        return self._fetch_orders_via_http(page, page_size)

    def _get_full_order_by_number(self, order_number):
        """Get full order JSON by order number from data.js or API."""
        path = self._get_data_file_path()
        if path and os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                content = content.replace("module.exports =", "").strip().rstrip(";")
                data = json.loads(content)
                full_orders = data.get("full_orders", [])
                for order in full_orders:
                    if str(order.get("order_number")) == str(order_number):
                        return order
            except Exception:
                pass

        # Fall back to HTTP API
        if requests:
            try:
                base_url = self._get_middleware_url().rstrip("/")
                url = "{0}/orders/{1}".format(base_url, order_number)
                resp = requests.get(url, timeout=10)
                resp.raise_for_status()
                return resp.json()
            except Exception:
                pass
        return None

    def __call__(self):
        request = self.request

        # Get query parameters - try form first, then direct request
        page_param = request.form.get("page") or request.get("page", "1")
        page_size_param = request.form.get("page_size") or request.get("page_size", "10")

        try:
            page = int(page_param)
            if page < 1:
                page = 1
        except (TypeError, ValueError):
            page = 1

        try:
            page_size = int(page_size_param)
            if page_size < 1:
                page_size = 10
        except (TypeError, ValueError):
            page_size = 10

        data = self._fetch_orders(page, page_size)

        self.orders = data.get("items", [])
        self.total = int(data.get("total", 0) or 0)
        # Use the page/page_size we calculated, not from data
        self.page = page
        self.page_size = page_size

        # Calculate total pages
        if self.page_size > 0 and self.total > 0:
            self.total_pages = int(
                (self.total + self.page_size - 1) / self.page_size
            )
        else:
            self.total_pages = 1

        # Highlight the Shopify Orders tab in the main navigation
        self.request.set("portal_tab", "shopify_orders")

        return self.index()


class UpdateClientListView(BrowserView):
    """Update clients_mapping in utils.js with current SENAITE clients."""

    def _get_utils_js_path(self):
        """Return path to shopify-senaite-middleware utils.js if it exists."""
        path = self._get_data_file_path()
        if not path:
            return None
        # Data file might be e.g. .../shopify-senaite-middleware/data/orders.js
        # utils.js is in .../shopify-senaite-middleware/utils.js
        base = os.path.dirname(path)
        # If we're in a subdir like 'data', go up one level
        if os.path.basename(base) == "data":
            base = os.path.dirname(base)
        utils_path = os.path.join(base, "utils.js")
        if os.path.isfile(utils_path):
            return utils_path
        return None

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

    def get_all_clients(self):
        """Get all clients from SENAITE catalog."""
        import logging
        logger = logging.getLogger("senaite.shopify")
        
        clients = []
        
        try:
            portal = api.portal.get()
            catalog = api.portal.get_tool("portal_catalog")
            
            # Try multiple approaches to get clients
            # Approach 1: Try to get clients folder and iterate
            try:
                clients_folder = portal.get("clients", None)
                if clients_folder:
                    logger.info("Found clients folder, iterating through contents")
                    for client_id, client_obj in clients_folder.items():
                        try:
                            if hasattr(client_obj, 'portal_type') and client_obj.portal_type == 'Client':
                                email = getattr(client_obj, 'getEmailAddress', lambda: '')() or ""
                                title = getattr(client_obj, 'Title', lambda: '')() or str(client_id)
                                
                                if title:
                                    clients.append({
                                        "name": title,
                                        "email": email.strip().lower() if email else "",
                                    })
                        except Exception as e:
                            logger.warning("Error processing client %s: %s", client_id, str(e))
                            continue
            except Exception as e:
                logger.info("Could not access clients folder: %s", str(e))
            
            # Approach 2: Use api.content.find
            if not clients:
                try:
                    logger.info("Trying api.content.find approach")
                    results = api.content.find(portal_type="Client", sort_on="sortable_title")
                    logger.info("api.content.find found %d results", len(results))
                    
                    for brain in results:
                        try:
                            client = brain.getObject()
                            email = getattr(client, 'getEmailAddress', lambda: '')() or ""
                            title = getattr(client, 'Title', lambda: '')() or str(brain.Title) if hasattr(brain, 'Title') else ""
                            
                            if title:
                                clients.append({
                                    "name": title,
                                    "email": email.strip().lower() if email else "",
                                })
                        except Exception as e:
                            logger.warning("Error getting client from brain: %s", str(e))
                            continue
                except Exception as e:
                    logger.warning("api.content.find failed: %s", str(e))
            
            # Approach 3: Direct catalog query
            if not clients:
                try:
                    logger.info("Trying direct catalog query")
                    brains = catalog(portal_type="Client", sort_on="sortable_title")
                    logger.info("Catalog query found %d brains", len(brains))
                    
                    for brain in brains:
                        try:
                            client = brain.getObject()
                            email = getattr(client, 'getEmailAddress', lambda: '')() or ""
                            title = getattr(client, 'Title', lambda: '')() or str(brain.Title) if hasattr(brain, 'Title') else ""
                            
                            if title:
                                clients.append({
                                    "name": title,
                                    "email": email.strip().lower() if email else "",
                                })
                        except Exception as e:
                            logger.warning("Error getting client object from brain: %s", str(e))
                            continue
                except Exception as e:
                    logger.warning("Direct catalog query failed: %s", str(e))
            
            logger.info("Successfully processed %d clients", len(clients))
            return clients
            
        except Exception as e:
            logger.error("Error fetching clients: %s", str(e))
            import traceback
            logger.error(traceback.format_exc())
            return []

    def __call__(self):
        request = self.request
        utils_path = self._get_utils_js_path()
        
class UpdateProductMappingView(BrowserView):
    """Update product to analysis profile mapping in utils.js."""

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

    def __call__(self):
        request = self.request
        utils_path = self._get_utils_js_path()
        
        if not utils_path:
            api.portal.show_message(
                "utils.js file not found. Please configure the data file path in control panel.",
                request, type="error"
            )
            return request.response.redirect(
                "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
            )
        
        # Get mapping data from form
        shopify_products = request.form.get("shopify_product", [])
        senaite_profiles = request.form.get("senaite_profile", [])
        
        # Handle single values (when only one row)
        if not isinstance(shopify_products, list):
            shopify_products = [shopify_products]
        if not isinstance(senaite_profiles, list):
            senaite_profiles = [senaite_profiles]
        
        # Build mapping dictionary
        product_mapping = {}
        for shopify_product, senaite_profile in zip(shopify_products, senaite_profiles):
            shopify_product = shopify_product.strip()
            senaite_profile = senaite_profile.strip()
            if shopify_product and senaite_profile:
                product_mapping[shopify_product] = senaite_profile
        
        try:
            # Read current utils.js
            with codecs.open(utils_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            
            # Update the mapping object in mapProductToAnalysis function
            import re
            # Find the function and its mapping object
            start_match = re.search(r'function\s+mapProductToAnalysis\s*\([^)]*\)\s*\{', content)
            if start_match:
                # Find the mapping = { ... } inside the function
                mapping_start = content.find("mapping", start_match.end())
                if mapping_start != -1:
                    brace = content.find("{", mapping_start)
                    if brace != -1:
                        # Count braces to find the end
                        depth = 1
                        end_pos = brace + 1
                        while end_pos < len(content) and depth > 0:
                            if content[end_pos] == '{':
                                depth += 1
                            elif content[end_pos] == '}':
                                depth -= 1
                            end_pos += 1
                        
                        # Build new mapping object
                        mapping_lines = []
                        for key, value in sorted(product_mapping.items()):
                            mapping_lines.append('        "{0}": "{1}",'.format(key.replace('"', '\\"'), value.replace('"', '\\"')))
                        
                        new_mapping = "    const mapping = {\n" + "\n".join(mapping_lines) + "\n    };"
                        
                        # Replace the mapping object
                        content = content[:brace] + new_mapping + content[end_pos:]
                    else:
                        api.portal.show_message(
                            "Could not find mapping object in utils.js",
                            request, type="error"
                        )
                        return request.response.redirect(
                            "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
                        )
                else:
                    api.portal.show_message(
                        "Could not find mapping variable in utils.js",
                        request, type="error"
                    )
                    return request.response.redirect(
                        "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
                    )
            else:
                api.portal.show_message(
                    "Could not find mapProductToAnalysis function in utils.js",
                    request, type="error"
                )
                return request.response.redirect(
                    "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
                )
            
            # Write back to file
            with codecs.open(utils_path, "w", encoding="utf-8") as f:
                f.write(content)
            
            api.portal.show_message(
                "Product mapping updated successfully. {0} mappings saved.".format(len(product_mapping)),
                request, type="info"
            )
        except Exception as e:
            import logging
            logger = logging.getLogger("senaite.shopify")
            logger.error("Error updating utils.js: %s", str(e))
            import traceback
            logger.error(traceback.format_exc())
            api.portal.show_message(
                "Error updating utils.js: {0}".format(str(e)),
                request, type="error"
            )
        
        return request.response.redirect(
            "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
        )


class DeleteShopifyOrderView(BrowserView):
    """Delete a Shopify order via the middleware and redirect to the orders list."""

    def __call__(self):
        request = self.request
        order_number = request.form.get("order_number") or request.get("order_number")
        if not order_number:
            return request.response.redirect(
                "{0}/@@shopify-orders".format(api.portal.get().absolute_url())
            )

        base_url = self._get_middleware_url().rstrip("/")
        url = "{0}/orders/{1}".format(base_url, order_number)

        try:
            if requests:
                resp = requests.delete(url, timeout=10)
                resp.raise_for_status()
        except Exception:
            pass  # Still redirect to list

        redirect_url = "{0}/@@shopify-orders".format(api.portal.get().absolute_url())
        page = request.form.get("page") or request.get("page")
        if page:
            redirect_url = "{0}?page={1}".format(redirect_url, page)
        return request.response.redirect(redirect_url)

    def _get_middleware_url(self):
        """Return the base URL of the Shopify middleware."""
        try:
            registry = api.portal.get_tool("portal_registry")
            value = registry.get("senaite.shopify.middleware_url", None)
            if value and value.strip():
                return value.strip()
        except Exception:
            pass
        return "http://localhost:3000"


class UpdateClientListView(BrowserView):
    """Update clients_mapping in utils.js with current SENAITE clients."""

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
        # Data file might be e.g. .../shopify-senaite-middleware/data/orders.js
        # utils.js is in .../shopify-senaite-middleware/utils.js
        base = os.path.dirname(path)
        # If we're in a subdir like 'data', go up one level
        if os.path.basename(base) == "data":
            base = os.path.dirname(base)
        utils_path = os.path.join(base, "utils.js")
        if os.path.isfile(utils_path):
            return utils_path
        return None

    def get_all_clients(self):
        """Get all clients from SENAITE catalog."""
        import logging
        logger = logging.getLogger("senaite.shopify")
        
        clients = []
        
        try:
            portal = api.portal.get()
            catalog = api.portal.get_tool("portal_catalog")
            
            # Try multiple approaches to get clients
            # Approach 1: Try to get clients folder and iterate
            try:
                clients_folder = portal.get("clients", None)
                if clients_folder:
                    logger.info("Found clients folder, iterating through contents")
                    for client_id, client_obj in clients_folder.items():
                        try:
                            if hasattr(client_obj, 'portal_type') and client_obj.portal_type == 'Client':
                                email = getattr(client_obj, 'getEmailAddress', lambda: '')() or ""
                                title = getattr(client_obj, 'Title', lambda: '')() or str(client_id)
                                
                                if title:
                                    clients.append({
                                        "name": title,
                                        "email": email.strip().lower() if email else "",
                                    })
                        except Exception as e:
                            logger.warning("Error processing client %s: %s", client_id, str(e))
                            continue
            except Exception as e:
                logger.info("Could not access clients folder: %s", str(e))
            
            # Approach 2: Use api.content.find
            if not clients:
                try:
                    logger.info("Trying api.content.find approach")
                    results = api.content.find(portal_type="Client", sort_on="sortable_title")
                    logger.info("api.content.find found %d results", len(results))
                    
                    for brain in results:
                        try:
                            client = brain.getObject()
                            email = getattr(client, 'getEmailAddress', lambda: '')() or ""
                            title = getattr(client, 'Title', lambda: '')() or str(brain.Title) if hasattr(brain, 'Title') else ""
                            
                            if title:
                                clients.append({
                                    "name": title,
                                    "email": email.strip().lower() if email else "",
                                })
                        except Exception as e:
                            logger.warning("Error getting client from brain: %s", str(e))
                            continue
                except Exception as e:
                    logger.warning("api.content.find failed: %s", str(e))
            
            # Approach 3: Direct catalog query
            if not clients:
                try:
                    logger.info("Trying direct catalog query")
                    brains = catalog(portal_type="Client", sort_on="sortable_title")
                    logger.info("Catalog query found %d brains", len(brains))
                    
                    for brain in brains:
                        try:
                            client = brain.getObject()
                            email = getattr(client, 'getEmailAddress', lambda: '')() or ""
                            title = getattr(client, 'Title', lambda: '')() or str(brain.Title) if hasattr(brain, 'Title') else ""
                            
                            if title:
                                clients.append({
                                    "name": title,
                                    "email": email.strip().lower() if email else "",
                                })
                        except Exception as e:
                            logger.warning("Error getting client object from brain: %s", str(e))
                            continue
                except Exception as e:
                    logger.warning("Direct catalog query failed: %s", str(e))
            
            logger.info("Successfully processed %d clients", len(clients))
            return clients
            
        except Exception as e:
            logger.error("Error fetching clients: %s", str(e))
            import traceback
            logger.error(traceback.format_exc())
            return []

    def __call__(self):
        request = self.request
        utils_path = self._get_utils_js_path()
        
        if not utils_path:
            api.portal.show_message(
                "utils.js file not found. Please configure the data file path in control panel.",
                request, type="error"
            )
            return request.response.redirect(
                "{0}/@@shopify-orders".format(api.portal.get().absolute_url())
            )
        
        # Get all clients from SENAITE
        clients = self.get_all_clients()
        
        if not clients:
            api.portal.show_message(
                "No clients found in SENAITE.",
                request, type="error"
            )
            return request.response.redirect(
                "{0}/@@shopify-orders".format(api.portal.get().absolute_url())
            )
        
        # Build clients_mapping object: client name -> email
        clients_mapping = {}
        for client in clients:
            name = client.get("name", "").strip()
            email = client.get("email", "").strip()
            if name and email:
                clients_mapping[name] = email
        
        try:
            # Read current utils.js
            with codecs.open(utils_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            
            # Check if clients_mapping already exists
            import re
            if re.search(r'(const|let|var)\s+clients_mapping\s*=', content):
                # Update existing clients_mapping - find the entire object including nested braces
                # Match from const/let/var clients_mapping = { ... } including semicolon
                pattern = r'(const|let|var)\s+clients_mapping\s*=\s*\{[^}]*\};?'
                # Try to match balanced braces
                start_match = re.search(r'(const|let|var)\s+clients_mapping\s*=\s*\{', content)
                if start_match:
                    start_pos = start_match.start()
                    brace_pos = content.find('{', start_match.end())
                    if brace_pos != -1:
                        # Count braces to find the end
                        depth = 1
                        end_pos = brace_pos + 1
                        while end_pos < len(content) and depth > 0:
                            if content[end_pos] == '{':
                                depth += 1
                            elif content[end_pos] == '}':
                                depth -= 1
                            end_pos += 1
                        # Replace the entire clients_mapping declaration
                        replacement = "const clients_mapping = " + json.dumps(clients_mapping, indent=4) + ";\n"
                        content = content[:start_pos] + replacement + content[end_pos:].lstrip()
                    else:
                        # Fallback: simple replacement
                        replacement = "const clients_mapping = " + json.dumps(clients_mapping, indent=4) + ";\n"
                        content = re.sub(pattern, replacement, content, flags=re.DOTALL)
                else:
                    # Fallback: simple replacement
                    replacement = "const clients_mapping = " + json.dumps(clients_mapping, indent=4) + ";\n"
                    content = re.sub(pattern, replacement, content, flags=re.DOTALL)
            else:
                # Add clients_mapping before module.exports
                clients_mapping_str = "\nconst clients_mapping = " + json.dumps(clients_mapping, indent=4) + ";\n\n"
                # Insert before module.exports
                if "module.exports" in content:
                    content = content.replace("module.exports", clients_mapping_str + "module.exports")
                else:
                    # Append at the end
                    content = content.rstrip() + clients_mapping_str
            
            # Write back to file
            with codecs.open(utils_path, "w", encoding="utf-8") as f:
                f.write(content)
            
            api.portal.show_message(
                "Client list updated successfully. {0} clients mapped.".format(len(clients_mapping)),
                request, type="info"
            )
        except Exception as e:
            import logging
            logger = logging.getLogger("senaite.shopify")
            logger.error("Error updating utils.js: %s", str(e))
            import traceback
            logger.error(traceback.format_exc())
            api.portal.show_message(
                "Error updating utils.js: {0}".format(str(e)),
                request, type="error"
            )
        
        return request.response.redirect(
            "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
        )


class UpdateProductMappingView(BrowserView):
    """Update product to analysis profile mapping in utils.js."""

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

    def __call__(self):
        request = self.request
        utils_path = self._get_utils_js_path()
        
        if not utils_path:
            api.portal.show_message(
                "utils.js file not found. Please configure the data file path in control panel.",
                request, type="error"
            )
            return request.response.redirect(
                "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
            )
        
        # Get mapping data from form
        shopify_products = request.form.get("shopify_product", [])
        senaite_profiles = request.form.get("senaite_profile", [])
        
        # Handle single values (when only one row)
        if not isinstance(shopify_products, list):
            shopify_products = [shopify_products]
        if not isinstance(senaite_profiles, list):
            senaite_profiles = [senaite_profiles]
        
        # Build mapping dictionary
        product_mapping = {}
        for shopify_product, senaite_profile in zip(shopify_products, senaite_profiles):
            shopify_product = shopify_product.strip()
            senaite_profile = senaite_profile.strip()
            if shopify_product and senaite_profile:
                product_mapping[shopify_product] = senaite_profile
        
        try:
            # Read current utils.js
            with codecs.open(utils_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            
            # Update the mapping object in mapProductToAnalysis function
            import re
            # Find the function and its mapping object
            start_match = re.search(r'function\s+mapProductToAnalysis\s*\([^)]*\)\s*\{', content)
            if start_match:
                # Find the mapping = { ... } inside the function
                mapping_start = content.find("mapping", start_match.end())
                if mapping_start != -1:
                    brace = content.find("{", mapping_start)
                    if brace != -1:
                        # Count braces to find the end
                        depth = 1
                        end_pos = brace + 1
                        while end_pos < len(content) and depth > 0:
                            if content[end_pos] == '{':
                                depth += 1
                            elif content[end_pos] == '}':
                                depth -= 1
                            end_pos += 1
                        
                        # Build new mapping object
                        mapping_lines = []
                        for key, value in sorted(product_mapping.items()):
                            mapping_lines.append('        "{0}": "{1}",'.format(key.replace('"', '\\"'), value.replace('"', '\\"')))
                        
                        new_mapping = "{\n" + "\n".join(mapping_lines) + "\n    }"
                        
                        # Replace the mapping object
                        content = content[:brace] + new_mapping + content[end_pos:]
                    else:
                        api.portal.show_message(
                            "Could not find mapping object in utils.js",
                            request, type="error"
                        )
                        return request.response.redirect(
                            "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
                        )
                else:
                    api.portal.show_message(
                        "Could not find mapping variable in utils.js",
                        request, type="error"
                    )
                    return request.response.redirect(
                        "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
                    )
            else:
                api.portal.show_message(
                    "Could not find mapProductToAnalysis function in utils.js",
                    request, type="error"
                )
                return request.response.redirect(
                    "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
                )
            
            # Write back to file
            with codecs.open(utils_path, "w", encoding="utf-8") as f:
                f.write(content)
            
            api.portal.show_message(
                "Product mapping updated successfully. {0} mappings saved.".format(len(product_mapping)),
                request, type="info"
            )
        except Exception as e:
            import logging
            logger = logging.getLogger("senaite.shopify")
            logger.error("Error updating utils.js: %s", str(e))
            import traceback
            logger.error(traceback.format_exc())
            api.portal.show_message(
                "Error updating utils.js: {0}".format(str(e)),
                request, type="error"
            )
        
        return request.response.redirect(
            "{0}/@@shopify-settings".format(api.portal.get().absolute_url())
        )
