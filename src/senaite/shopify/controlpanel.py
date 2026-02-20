# -*- coding: utf-8 -*-
"""Control panel for Shopify integration settings."""

from plone.app.registry.browser.controlpanel import ControlPanelFormWrapper
from plone.app.registry.browser.controlpanel import RegistryEditForm
from plone.z3cform import layout
from senaite.shopify import _
from senaite.shopify.interfaces import IShopifySettings


class ShopifyControlPanelForm(RegistryEditForm):
    """Control panel form for Shopify settings."""

    schema = IShopifySettings
    schema_prefix = "senaite.shopify"
    label = _("Shopify Integration")


ShopifyControlPanelView = layout.wrap_form(
    ShopifyControlPanelForm, ControlPanelFormWrapper
)
