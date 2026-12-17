from urllib.parse import quote

import requests
import streamlit as st


def render(api_url, req):
    base = f"{api_url}/attachments/{req['id']}"
    auth = st.session_state.auth

    def call(method, url, **kw):
        try:
            r = requests.request(method, url, auth=auth, timeout=60, **kw)
        except requests.RequestException:
            st.error("Cannot reach the backend.")
            return None
        if not r.ok:
            st.error(f"Attachment error {r.status_code}: {r.text[:200]}")
            return None
        return r

    listing = call("get", base)
    if listing is None:
        return
    editable = req["status"] in ("draft", "returned") and req["owner"] == auth[0]
    st.write("**Attachments**" if listing.json() else "No attachments")
    for name in listing.json():
        url = f"{base}/{quote(name)}"
        found = call("get", url)
        if found:
            st.download_button(f"Download {name}", found.content, name, key=f"get{url}")
        if editable and st.button(f"Remove {name}", key=f"del{url}") and call("delete", url):
            st.rerun()
    if editable:
        with st.form(f"attach{req['id']}", clear_on_submit=True):
            file = st.file_uploader("Add a bill or certificate", type=["pdf", "png", "jpg", "jpeg"])
            if st.form_submit_button("Attach") and file:
                if call("post", base, files={"file": (file.name, file.getvalue())}):
                    st.rerun()
