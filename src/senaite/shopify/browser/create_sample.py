# -*- coding: utf-8 -*-
"""Browser view to create samples from Shopify orders."""

from Products.Five import BrowserView
from plone import api
import json
import os
import re
import codecs
try:
    from urllib.parse import quote_plus
except ImportError:
    from urllib import quote_plus

# Default product -> analysis profile title mapping (mirrors shopify-senaite-middleware utils.js)
DEFAULT_PRODUCT_PROFILE_MAPPING = {
    "pH Test": "pH",
    "USP <71> Sterility Test": "Sterility USP<71>",
    "Syringe Vacuum Test": "Syringe Vacuum Test",
    "Tirzepatide Assay": "TM-1001 Tirzepatide",
    "Semaglutide Assay": "TM-1002 Semaglutide",
    "Retatrutide Assay": "TM-1004 Retatrutide",
    "Cagrilintide Assay": "TM-1005 Cagrilintide",
    "BPC-157 Assay": "TM-1006 BPC-157 & TB-500",
    "TB-500 (TB4) Assay": "TM-1006 BPC-157 & TB-500",
    "Ipamorelin Assay": "TM-1007 Ipamorelin & CJC-1295",
    "USP <85> Bacterial Endotoxin": "TM-1008 USP <85> Bacterial Endotoxin",
    "Mazdutide Assay": "TM-1010 Mazdutide",
    "SS-31 Elamipretide Assay": "TM-1011 SS-31",
    "Tesamorelin Assay": "TM-1012 Tesamorelin",
    "CJC-1295 (no DAC) Assay": "TM-1007 Ipamorelin & CJC-1295",
}


class CreateSampleFromOrderView(BrowserView):
    """View to create a sample from a Shopify order.

    Retrieves the full order data and prepares it for sample creation.
    """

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

    def _get_product_to_profile_mapping(self):
        """Load product name -> analysis profile title mapping from utils.js, or use default."""
        utils_path = self._get_utils_js_path()
        if not utils_path:
            return dict(DEFAULT_PRODUCT_PROFILE_MAPPING)
        try:
            with codecs.open(utils_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            # Find mapping = { ... }; by balancing braces (so strings with } don't break)
            start = content.find("mapping")
            if start == -1:
                return dict(DEFAULT_PRODUCT_PROFILE_MAPPING)
            brace = content.find("{", start)
            if brace == -1:
                return dict(DEFAULT_PRODUCT_PROFILE_MAPPING)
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
            if mapping:
                return mapping
        except Exception:
            pass
        return dict(DEFAULT_PRODUCT_PROFILE_MAPPING)

    def _get_full_order(self, order_number):
        """Get full order JSON by order number."""
        path = self._get_data_file_path()
        if not path or not os.path.isfile(path):
            return None

        # Normalize order_number for comparison (handle both int and string)
        # Convert to both int and string for flexible matching
        try:
            search_num_int = int(order_number)
        except (ValueError, TypeError):
            search_num_int = None
        search_num_str = str(order_number).strip()

        try:
            # Python 2 compatible file reading
            with codecs.open(path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            content = content.replace("module.exports =", "").strip().rstrip(";")
            data = json.loads(content)
            
            # Try full_orders first
            full_orders = data.get("full_orders", [])
            if full_orders and isinstance(full_orders, list):
                for order in full_orders:
                    if not isinstance(order, dict):
                        continue
                    order_num = order.get("order_number")
                    if order_num is None:
                        continue
                    # Simple comparison: try both string and int
                    if str(order_num).strip() == search_num_str:
                        return order
                    if search_num_int is not None and order_num == search_num_int:
                        return order
            
            # Fallback: if full_orders is empty or order not found, try simplified orders
            orders = data.get("orders", [])
            if orders and isinstance(orders, list):
                for order in orders:
                    if not isinstance(order, dict):
                        continue
                    order_num = order.get("order_number")
                    if order_num is None:
                        continue
                    # Simple comparison: try both string and int
                    if str(order_num).strip() == search_num_str:
                        return order
                    if search_num_int is not None and order_num == search_num_int:
                        return order
                    
        except Exception as e:
            # Log error for debugging
            try:
                import logging
                logger = logging.getLogger("senaite.shopify")
                logger.error("Error reading order %s from data.js: %s", order_number, str(e))
            except Exception:
                pass
        
        return None

    def _find_client_by_email(self, email):
        """Find client in SENAITE by email address."""
        if not email:
            return None
        try:
            catalog = api.portal.get_tool("portal_catalog")
            normalized_email = email.strip().lower()
            # Search by portal_type instead of interface
            brains = catalog(
                portal_type="Client",
                getEmailAddress=normalized_email,
            )
            for brain in brains:
                try:
                    client = brain.getObject()
                    if (
                        client.getEmailAddress()
                        and client.getEmailAddress().strip().lower() == normalized_email
                    ):
                        return client
                except Exception:
                    continue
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
                                uid = getattr(client_obj, 'UID', lambda: '')() or ""
                                
                                if uid:
                                    clients.append({
                                        "uid": uid,
                                        "title": title,
                                        "email": email,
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
                            uid = getattr(client, 'UID', lambda: '')() or ""
                            
                            if uid:
                                clients.append({
                                    "uid": uid,
                                    "title": title,
                                    "email": email,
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
                            uid = getattr(client, 'UID', lambda: '')() or ""
                            
                            if uid:
                                clients.append({
                                    "uid": uid,
                                    "title": title,
                                    "email": email,
                                })
                        except Exception as e:
                            logger.warning("Error getting client object from brain: %s", str(e))
                            continue
                except Exception as e:
                    logger.warning("Direct catalog query failed: %s", str(e))
            
            logger.info("Successfully processed %d clients using various approaches", len(clients))
            return clients
            
        except Exception as e:
            logger.error("Error fetching clients: %s", str(e))
            import traceback
            logger.error(traceback.format_exc())
            return []

    def get_all_analysis_profiles(self):
        """Get all analysis profiles from SENAITE catalog.
        
        Uses the same approach as Senaite core:
        - Access folder via bika_setup/bika_analysisprofiles
        - Use senaite_catalog_setup catalog
        - Portal type is "AnalysisProfile"
        """
        import logging
        logger = logging.getLogger("senaite.shopify")
        
        profiles = []
        
        try:
            portal = api.portal.get()
            
            # Approach 1: Use the same method as BikaContentVocabulary - direct folder traversal
            # This is how Senaite core does it (see bika/lims/vocabularies/__init__.py)
            try:
                # Traverse to bika_setup/bika_analysisprofiles folder (same as Senaite core)
                profiles_folder = portal.restrictedTraverse("bika_setup/bika_analysisprofiles")
                if profiles_folder:
                    logger.info("Found bika_analysisprofiles folder via traversal")
                    # Get objects directly from folder using objectValues (same as BikaContentVocabulary)
                    objects = list(profiles_folder.objectValues("AnalysisProfile"))
                    logger.info("Found %d AnalysisProfile objects in folder", len(objects))
                    
                    # Filter by active status (same as BikaContentVocabulary)
                    try:
                        from bika.lims.utils import is_active
                        objects = filter(is_active, objects)
                        objects = list(objects)
                        logger.info("After filtering active: %d objects", len(objects))
                    except ImportError:
                        logger.warning("Could not import is_active filter, including all objects")
                    
                    for profile_obj in objects:
                        try:
                            title = getattr(profile_obj, 'Title', lambda: '')() or ""
                            uid = getattr(profile_obj, 'UID', lambda: '')() or ""
                            
                            if uid and title:
                                profiles.append({
                                    "uid": uid,
                                    "title": title,
                                })
                                logger.info("Added analysis profile: %s (UID: %s)", title, uid)
                        except Exception as e:
                            logger.warning("Error processing analysis profile: %s", str(e))
                            continue
            except Exception as e:
                logger.info("Could not traverse to bika_analysisprofiles folder: %s", str(e))
            
            # Approach 2: Use senaite_catalog_setup catalog (same as Senaite core uses)
            if not profiles:
                try:
                    logger.info("Trying senaite_catalog_setup catalog query")
                    setup_catalog = api.portal.get_tool("senaite_catalog_setup")
                    brains = setup_catalog(portal_type="AnalysisProfile", sort_on="sortable_title")
                    logger.info("senaite_catalog_setup found %d AnalysisProfile brains", len(brains))
                    
                    for brain in brains:
                        try:
                            profile = brain.getObject()
                            title = getattr(profile, 'Title', lambda: '')() or str(brain.Title) if hasattr(brain, 'Title') else ""
                            uid = getattr(profile, 'UID', lambda: '')() or ""
                            
                            if uid and title:
                                profiles.append({
                                    "uid": uid,
                                    "title": title,
                                })
                                logger.info("Added analysis profile via senaite_catalog_setup: %s (UID: %s)", title, uid)
                        except Exception as e:
                            logger.warning("Error getting analysis profile from brain: %s", str(e))
                            continue
                except Exception as e:
                    logger.warning("senaite_catalog_setup query failed: %s", str(e))
            
            # Approach 3: Fallback to regular portal_catalog
            if not profiles:
                try:
                    logger.info("Trying portal_catalog as fallback")
                    catalog = api.portal.get_tool("portal_catalog")
                    brains = catalog(portal_type="AnalysisProfile", sort_on="sortable_title")
                    logger.info("portal_catalog found %d AnalysisProfile brains", len(brains))
                    
                    for brain in brains:
                        try:
                            profile = brain.getObject()
                            title = getattr(profile, 'Title', lambda: '')() or str(brain.Title) if hasattr(brain, 'Title') else ""
                            uid = getattr(profile, 'UID', lambda: '')() or ""
                            
                            if uid and title:
                                profiles.append({
                                    "uid": uid,
                                    "title": title,
                                })
                                logger.info("Added analysis profile via portal_catalog: %s (UID: %s)", title, uid)
                        except Exception as e:
                            logger.warning("Error getting analysis profile from brain: %s", str(e))
                            continue
                except Exception as e:
                    logger.warning("portal_catalog query failed: %s", str(e))
            
            logger.info("Successfully processed %d analysis profiles", len(profiles))
            return profiles
            
        except Exception as e:
            logger.error("Error fetching analysis profiles: %s", str(e))
            import traceback
            logger.error(traceback.format_exc())
            return []

    def _extract_sample_data_from_order(self, order):
        """Extract sample creation data from Shopify order."""
        if not order:
            return None

        customer = order.get("customer", {})
        line_items = order.get("line_items", [])
        order_number = order.get("order_number")
        customer_email = customer.get("email", "")

        # Find client in SENAITE
        client = self._find_client_by_email(customer_email)
        client_path = None
        if client:
            client_path = "/".join(client.getPhysicalPath())

        samples_data = []
        for item in line_items:
            properties = item.get("properties", [])
            product_title = item.get("title", "")

            # Extract properties
            client_reference = ""
            client_sample_id = ""
            is_rush_test = False
            is_failure_identification = False
            is_bundled_with_sterility = False
            is_bundled_with_endotoxin = False

            for prop in properties:
                prop_name = prop.get("name", "")
                prop_value = prop.get("value", "")

                if prop_name == "Label Claim":
                    client_reference = prop_value
                elif prop_name == "Client Sample ID":
                    client_sample_id = prop_value
                elif prop_name == "Add-ons:":
                    if prop_value and "Rush Testing" in prop_value:
                        is_rush_test = True
                elif prop_name == "Failure Identification":
                    if prop_value and "Send for identification" in prop_value:
                        is_failure_identification = True
                elif prop_name == "Additional Testing":
                    if prop_value:
                        if "Sterility" in prop_value:
                            is_bundled_with_sterility = True
                        if "Endotoxin" in prop_value:
                            is_bundled_with_endotoxin = True

            sample_data = {
                "order_number": order_number,
                "product_title": product_title,
                "client_email": customer.get("email", ""),
                "client_name": "{0} {1}".format(
                    customer.get("first_name", ""),
                    customer.get("last_name", "")
                ).strip(),
                "client_reference": client_reference,
                "client_sample_id": client_sample_id,
                "is_rush_test": is_rush_test,
                "is_failure_identification": is_failure_identification,
                "is_bundled_with_sterility": is_bundled_with_sterility,
                "is_bundled_with_endotoxin": is_bundled_with_endotoxin,
                "line_item": item,
            }
            samples_data.append(sample_data)

        return {
            "order": order,
            "customer": customer,
            "samples": samples_data,
            "client": client,
            "client_path": client_path,
        }

    def get_create_sample_url(self, sample_data, client_path=None):
        """Build URL for creating a sample with pre-filled data."""
        # Get portal root for samples folder
        portal = api.portal.get()
        portal_path = "/".join(portal.getPhysicalPath())
        
        # SENAITE uses /samples/ar_add for creating analysis requests
        # URL is relative to portal root, not client
        base_url = "{0}/samples/ar_add?ar_count=1".format(portal_path)
        
        # Get original order number (for Tracking Number)
        original_order_number = str(sample_data.get("order_number", ""))
        
        # Build order number with modifiers (matching middleware logic)
        order_number = original_order_number
        if sample_data.get("is_rush_test"):
            order_number = "{0}-Rush".format(order_number)
        if sample_data.get("product_title") == "USP <71> Sterility Test":
            order_number = "{0}-Sterility".format(order_number)
        if sample_data.get("product_title") == "USP <85> Bacterial Endotoxin":
            order_number = "{0}-Endo".format(order_number)
        if sample_data.get("is_failure_identification"):
            order_number = "{0}-w/ID".format(order_number)
        
        # Build URL parameters for pre-filling form fields.
        # SENAITE ar_add uses repeatable fields; first row is index 0, so we use
        # both "FieldName-0" (common in SENAITE/Plone) and "form.field.FieldName".
        params = []
        def add(name, value):
            if value is None or value == "":
                return
            v = quote_plus(str(value).strip())
            params.append("{0}={1}".format(name, v))

        # Tracking Number (original order number)
        if original_order_number:
            add("TrackingNumber-0", original_order_number)
            add("form.field.TrackingNumber", original_order_number)
        # Client Order Number (with modifiers)
        if order_number:
            add("ClientOrderNumber-0", order_number)
            add("form.field.ClientOrderNumber", order_number)
        # Client Reference (Label Claim)
        client_reference = sample_data.get("client_reference", "") or ""
        if client_reference:
            add("ClientReference-0", client_reference)
            add("form.field.ClientReference", client_reference)
        # Client Sample ID
        client_sample_id = sample_data.get("client_sample_id", "") or ""
        if client_sample_id:
            add("ClientSampleID-0", client_sample_id)
            add("form.field.ClientSampleID", client_sample_id)
        # Client (UID) for pre-selection
        if client_path:
            try:
                client_email = sample_data.get("client_email", "")
                if client_email:
                    client = self._find_client_by_email(client_email)
                    if client:
                        client_uid = client.UID()
                        add("Client-0", client_uid)
                        add("form.field.Client", client_uid)
            except Exception:
                pass

        if params:
            base_url = "{0}&{1}".format(base_url, "&".join(params))
        return base_url

    def get_create_sample_form_data(self, sample_data, client_path=None, client_uid=None, analysis_profile_uid=None):
        """Return (ar_add_base_url, list of (field_name, value)) for building a GET form.
        Use this in a form with method="GET" and hidden inputs so SENAITE receives the params.
        """
        portal = api.portal.get()
        portal_path = "/".join(portal.getPhysicalPath())
        base_url = "{0}/samples/ar_add".format(portal_path)

        original_order_number = str(sample_data.get("order_number", ""))
        order_number = original_order_number
        if sample_data.get("is_rush_test"):
            order_number = "{0}-Rush".format(order_number)
        if sample_data.get("product_title") == "USP <71> Sterility Test":
            order_number = "{0}-Sterility".format(order_number)
        if sample_data.get("product_title") == "USP <85> Bacterial Endotoxin":
            order_number = "{0}-Endo".format(order_number)
        if sample_data.get("is_failure_identification"):
            order_number = "{0}-w/ID".format(order_number)

        fields = []
        if original_order_number:
            fields.append(("ar_count", "1"))
            fields.append(("TrackingNumber-0", original_order_number))
            fields.append(("ClientOrderNumber-0", order_number))
        client_reference = sample_data.get("client_reference", "") or ""
        if client_reference:
            fields.append(("ClientReference-0", client_reference))
        client_sample_id = sample_data.get("client_sample_id", "") or ""
        if client_sample_id:
            fields.append(("ClientSampleID-0", client_sample_id))
        
        # Use provided client_uid, or fall back to finding by email
        if client_uid:
            fields.append(("Client-0", client_uid))
        elif client_path and sample_data.get("client_email"):
            try:
                client = self._find_client_by_email(sample_data.get("client_email", ""))
                if client:
                    fields.append(("Client-0", client.UID()))
            except Exception:
                pass
        
        # Add analysis profile if provided
        if analysis_profile_uid:
            fields.append(("Profiles-0", analysis_profile_uid))
        
        return {"base_url": base_url, "form_fields": fields}

    def __call__(self):
        request = self.request
        # Get order_number from query string (form) or direct request
        order_number = (
            request.form.get("order_number")
            or request.get("order_number")
            or request.form.get("order")
            or request.get("order")
        )

        if not order_number:
            api.portal.show_message(
                "Order number is required", request, type="error"
            )
            return self.request.response.redirect(
                "{0}/@@shopify-orders".format(api.portal.get().absolute_url())
            )

        # Get full order
        order = self._get_full_order(order_number)
        if not order:
            # Try to provide more helpful error message with debugging info
            path = self._get_data_file_path()
            error_msg = "Order not found: {0}".format(order_number)
            if path and os.path.isfile(path):
                try:
                    with codecs.open(path, "r", encoding="utf-8", errors="replace") as f:
                        content = f.read()
                    content = content.replace("module.exports =", "").strip().rstrip(";")
                    data = json.loads(content)
                    full_orders = data.get("full_orders", [])
                    orders = data.get("orders", [])
                    full_orders_count = len(full_orders) if isinstance(full_orders, list) else 0
                    orders_count = len(orders) if isinstance(orders, list) else 0
                    
                    # Check if order exists in either array
                    found_in_full = False
                    found_in_simple = False
                    if full_orders_count > 0:
                        for o in full_orders[:5]:  # Check first 5
                            if str(o.get("order_number", "")) == str(order_number):
                                found_in_full = True
                                break
                    if orders_count > 0:
                        for o in orders[:5]:  # Check first 5
                            if str(o.get("order_number", "")) == str(order_number):
                                found_in_simple = True
                                break
                    
                    error_msg += " (Found {0} full orders, {1} simplified orders".format(
                        full_orders_count, orders_count
                    )
                    if found_in_full or found_in_simple:
                        error_msg += ", order exists but lookup failed"
                    error_msg += ")"
                except Exception as e:
                    error_msg += " (Error reading data.js: {0})".format(str(e))
            api.portal.show_message(error_msg, request, type="error")
            return self.request.response.redirect(
                "{0}/@@shopify-orders".format(api.portal.get().absolute_url())
            )

        # Extract sample data
        self.order_data = self._extract_sample_data_from_order(order)
        self.order = order
        self.order_number = order_number
        
        # Get all clients and analysis profiles for dropdowns
        all_clients = self.get_all_clients()
        all_analysis_profiles = self.get_all_analysis_profiles()
        
        # Store as instance variables
        self.all_clients = all_clients
        self.all_analysis_profiles = all_analysis_profiles
        
        # Build JavaScript object for analysis profiles (title -> uid)
        analysis_profiles_js = {}
        for profile in all_analysis_profiles:
            if isinstance(profile, dict) and profile.get('title') and profile.get('uid'):
                title = profile.get('title', '')
                uid = profile.get('uid', '')
                analysis_profiles_js[title] = uid
        self.analysis_profiles_js = json.dumps(analysis_profiles_js)

        # Product name -> profile title mapping from utils.js (single source of truth)
        product_mapping = self._get_product_to_profile_mapping()
        self.product_mapping_js = json.dumps(product_mapping)

        # Debug logging
        import logging
        logger = logging.getLogger("senaite.shopify")
        logger.info("Found %d clients and %d analysis profiles", 
                   len(all_clients), len(all_analysis_profiles))

        # Highlight the Shopify Orders tab
        self.request.set("portal_tab", "shopify_orders")

        return self.index()
