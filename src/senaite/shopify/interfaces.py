# -*- coding: utf-8 -*-
"""Module where all interfaces, events and exceptions live."""

from senaite.shopify import _
from zope.interface import Interface
from zope.publisher.interfaces.browser import IDefaultBrowserLayer
from zope import schema


class ISenaiteShopifyLayer(IDefaultBrowserLayer):
    """Marker interface that defines a browser layer."""


class IShopifySettings(Interface):
    """Settings for Shopify integration."""

    data_file_path = schema.TextLine(
        title=_(u"Path to data.js file"),
        description=_(
            u"Absolute path to the shopify-senaite-middleware data.js file "
            u"(e.g. /home/senaite/shopify-senaite-middleware/data.js). "
            u"Leave empty to fetch from middleware HTTP API instead."
        ),
        default=u"/home/senaite/shopify-senaite-middleware/data.js",
        required=False,
    )
