# -*- coding: utf-8 -*-
"""Adapters to pre-fill SENAITE ar_add form from request (e.g. from Shopify Create Sample).

SENAITE's Analysis Request add view (ar_add) uses IGetDefaultFieldValueARAddHook
adapters to get default values. We read from request GET/POST params so that
when the user is sent from the Shopify order page to /samples/ar_add with
params like ClientOrderNumber-0=1234, these adapters return those values.
"""


def _get_param(request, base_name, index=0):
    """Get param from request (GET or form). SENAITE uses fieldname-0 for first row."""
    key = "{}-{}".format(base_name, index)
    value = request.get(key)
    if value is None:
        value = request.form.get(key)
    if value is not None and hasattr(value, "strip"):
        return value.strip() or None
    return value


class ClientOrderNumberDefaultValueHook(object):
    """Return ClientOrderNumber from request (e.g. ClientOrderNumber-0)."""

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        return _get_param(self.request, "ClientOrderNumber", 0)


class TrackingNumberDefaultValueHook(object):
    """Return TrackingNumber from request (e.g. TrackingNumber-0)."""

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        return _get_param(self.request, "TrackingNumber", 0)


class ClientReferenceDefaultValueHook(object):
    """Return ClientReference from request (e.g. ClientReference-0)."""

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        return _get_param(self.request, "ClientReference", 0)


class ClientSampleIDDefaultValueHook(object):
    """Return ClientSampleID from request (e.g. ClientSampleID-0)."""

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        return _get_param(self.request, "ClientSampleID", 0)


class ClientDefaultValueHook(object):
    """Return Client UID from request (Client-0) for pre-selecting client.
    Same pattern as ProfilesDefaultValueHook: get param from request, return UID as-is.
    """

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        uid = _get_param(self.request, "Client", 0)
        if not uid:
            return None
        # Return the UID as-is (same as Profiles adapter)
        return uid


class Client0DefaultValueHook(object):
    """Return Client UID from request (Client-0) for pre-selecting client.
    Same pattern as ProfilesDefaultValueHook: get param from request, return UID as-is.
    Handles the case where Senaite uses 'Client-0' as the field name.
    """

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        # Get Client-0 from request (same pattern as Profiles: _get_param uses "Profiles", 0 -> Profiles-0)
        uid = _get_param(self.request, "Client", 0)
        if not uid:
            return None
        # Return the UID as-is (same as Profiles adapter)
        return uid


class ProfilesDefaultValueHook(object):
    """Return Analysis Profile UID(s) from request (Profiles-0) for pre-selecting profile(s)."""

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        uid = _get_param(self.request, "Profiles", 0)
        if not uid:
            return None
        # Return the UID as-is (Senaite expects UID string or list of UIDs)
        # If multiple profiles are needed, they would be comma-separated or in Profiles-0, Profiles-1, etc.
        return uid


def _get_default_sample_type_uid():
    """Return UID of Sample Type with title 'Sample' from bika_setup/bika_sampletypes."""
    try:
        from plone import api
        portal = api.portal.get()
        folder = portal.restrictedTraverse("bika_setup/bika_sampletypes", None)
        if folder is None:
            return None
        for obj in folder.objectValues("SampleType"):
            if getattr(obj, "Title", lambda: "")() == "Sample":
                return getattr(obj, "UID", lambda: "")()
        # Fallback: use first sample type if no "Sample" found
        types = folder.objectValues("SampleType")
        if types:
            return getattr(types[0], "UID", lambda: "")()
    except Exception:
        pass
    return None


class SampleTypeDefaultValueHook(object):
    """Return Sample Type UID for default 'Sample'.
    If SampleType-0 is in request, return it; else return UID of Sample Type titled 'Sample'.
    """

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        uid = _get_param(self.request, "SampleType", 0)
        if uid:
            return uid
        return _get_default_sample_type_uid()


class DateSampledDefaultValueHook(object):
    """Return current date and time for Date Sampled.
    If DateSampled-0 is in request, return it; else return current datetime in ISO8601 format.
    """

    def __init__(self, request):
        self.request = request

    def __call__(self, context):
        value = _get_param(self.request, "DateSampled", 0)
        if value:
            return value
        try:
            from DateTime import DateTime
            return DateTime().ISO8601()
        except Exception:
            try:
                from datetime import datetime
                return datetime.now().isoformat()
            except Exception:
                return None
