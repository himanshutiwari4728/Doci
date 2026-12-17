import os
from io import BytesIO

import geonamescache
import requests
import streamlit as st

import attachment_ui
from docx import Document

API = os.getenv("API_URL", "http://127.0.0.1:8000")
st.set_page_config(page_title="Doci")
st.title("Doci")


def api(method, path, **kw):
    try:
        r = requests.request(method, API + path, auth=st.session_state.auth, timeout=300, **kw)
        body = r.json()
    except (requests.RequestException, ValueError):
        st.error("Cannot reach the backend or it failed. Try again.")
        st.stop()
    if not r.ok:
        st.error(body.get("detail", "Request failed"))
        st.stop()
    return body


if not st.session_state.get("auth"):
    with st.form("login"):
        name = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        auth = (name.strip(), password)
        try:
            r = requests.get(f"{API}/me", auth=auth, timeout=30)
        except requests.RequestException as e:
            st.error(f"Could not connect to {API}: {e}")
        else:
            if r.ok:
                st.session_state["auth"] = auth
                st.rerun()
            st.error(f"Backend replied {r.status_code}: {r.text[:200]}")
    st.stop()

st.sidebar.write(f"Signed in as **{st.session_state.auth[0]}**")
if st.sidebar.button("Sign out"):
    st.session_state.clear()
    st.rerun()
page = st.sidebar.radio("Go to", ["Chat", "New request", "My requests", "Approval inbox"])


def show(r):
    st.write(f"Status: **{r['status']}**" +
             (f", waiting for {r['waiting_for']}" if r["waiting_for"] else ""))
    if r["check_status"] != "passed":
        st.warning("Check carefully: " + ("; ".join(map(str, r["issues"])) or "not AI-checked"))
    st.text(r["text"])
    for h in r["history"]:
        st.caption(f"{h['at']}: {h['by']} {h['action']} {h['comment']}")
    attachment_ui.render(API, r)


@st.cache_data
def world():
    gc = geonamescache.GeonamesCache()
    names = {code: c["name"] for code, c in gc.get_countries().items()}
    places = {}
    for city in gc.get_cities().values():
        places.setdefault(names.get(city["countrycode"]), set()).add(city["name"])
    return {n: sorted(places.get(n, [])) for n in sorted(names.values())}


def choose_location(sites):
    kind = st.radio("Location type", ["Company site", "Anywhere in the world"], horizontal=True)
    if kind == "Company site":
        return st.selectbox("Working location", sites, index=None)
    countries = world()
    country = st.selectbox("Country", list(countries), index=None)
    if not country:
        return None
    city = st.selectbox("City", countries[country] + ["Other (type it)"], index=None,
                        key=f"city-{country}")
    if city == "Other (type it)":
        city = st.text_input("City or town name").strip()
    return f"{city}, {country}" if city else None


def submit_button(r):
    if r["status"] == "draft" and st.button("Send for approval", key=f"send{r['id']}"):
        api("post", f"/requests/{r['id']}/submit")
        st.session_state.pop("draft", None)
        st.session_state.flash = f"Request {r['id']} sent for approval."
        st.rerun()


if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))

if page == "Chat":
    cfg = api("get", "/options")
    location = choose_location(list(cfg["locations"]))
    if not location:
        st.info("Choose your location to start chatting.")
        st.stop()
    state = st.session_state
    if state.get("chat_location") != location or st.sidebar.button("New chat"):
        state.chat_location, state.messages = location, []
        state.choice, state.data, state.version = None, {}, 0
        state.pop("draft", None)

    typed = st.chat_input("e.g. I need leave next Monday")
    if not state.messages:
        st.write("Tell me what you need, or try one of these:")
        for example in ["I need leave next Monday", "I want to claim travel expenses",
                        "I need access to a system"]:
            if st.button(example):
                typed = example
    if typed:
        with st.spinner("Reading your request..."):
            out = api("post", "/chat", json={"location": location, "text": (
                f"(You asked: {state.messages[-1][1]}) " if state.messages else "") + typed,
                "current": state.choice, "data": state.data})
        state.messages += [("user", typed), ("assistant", out["reply"])]
        state.choice, state.data = out["choice"], out["data"]
        state.version += 1
        state.pop("draft", None)

    for role, message in state.messages:
        st.chat_message(role).markdown(message)

    if state.choice:
        department, document = state.choice.split("|")
        fields = cfg["departments"][department][document]["fields"]
        filled = sum(bool(state.data.get(x)) for x in fields)
        st.progress(filled / len(fields), text=f"{filled} of {len(fields)} details collected")
        with st.form("chat_details"):
            values = {x: st.text_input(x, value=state.data.get(x, ""),
                                       key=f"chat{state.version}{x}") for x in fields}
            if st.form_submit_button("Create document"):
                state.data = values
                with st.spinner("Drafting and checking..."):
                    state.draft = ("chat", api("post", "/documents", json={
                        "location": location, "department": department,
                        "document": document, "data": values}))
        saved_key, draft = state.get("draft", (None, None))
        if saved_key == "chat":
            show(draft)
            submit_button(draft)
elif page == "New request":
    cfg = api("get", "/options")
    location = choose_location(list(cfg["locations"]))
    if not location:
        st.stop()
    department = st.selectbox("Department", cfg["locations"].get(location, list(cfg["departments"])),
                              index=None)
    if not department:
        st.stop()
    document = st.selectbox("Document", list(cfg["departments"][department]), index=None)
    if not document:
        st.stop()
    spec = cfg["departments"][department][document]
    st.caption("Approval route: " + " → ".join(spec["route"]))
    key = f"{location}|{department}|{document}"
    with st.form(key):
        data = {f: st.text_input(f, key=f"{key}|{f}") for f in spec["fields"]}
        if st.form_submit_button("Create draft"):
            with st.spinner("Drafting and checking..."):
                st.session_state.draft = (key, api("post", "/documents", json={
                    "location": location, "department": department,
                    "document": document, "data": data}))
    saved_key, draft = st.session_state.get("draft", (None, None))
    if saved_key == key:
        show(draft)
        submit_button(draft)
else:
    box = "mine" if page == "My requests" else "inbox"
    items = api("get", f"/requests/{box}")
    if not items:
        st.info("Nothing here yet.")
    for r in items:
        with st.expander(f"#{r['id']} {r['document']}, {r['location']} ({r['owner']}, {r['status']})"):
            show(r)
            if box == "mine":
                submit_button(r)
                if r["status"] == "returned":
                    with st.form(f"edit{r['id']}"):
                        data = {f: st.text_input(f, value=v, key=f"e{r['id']}{f}")
                                for f, v in r["data"].items()}
                        if st.form_submit_button("Save changes and redraft"):
                            api("put", f"/requests/{r['id']}", json={"data": data})
                            st.session_state.flash = "Draft updated. Open it and send for approval."
                            st.rerun()
                doc, buf = Document(), BytesIO()
                doc.add_paragraph(r["text"])
                doc.add_paragraph(f"Status: {r['status']}")
                for h in r["history"]:
                    doc.add_paragraph(f"{h['at']}: {h['by']} {h['action']} {h['comment']}")
                doc.save(buf)
                st.download_button("Download Word file", buf.getvalue(),
                                   f"request-{r['id']}.docx", key=f"dl{r['id']}")
            else:
                comment = st.text_input("Comment", key=f"c{r['id']}")
                for col, (label, action) in zip(st.columns(3), [
                        ("Approve", "approve"), ("Reject", "reject"), ("Send back", "return")]):
                    if col.button(label, key=f"{action}{r['id']}"):
                        api("post", f"/requests/{r['id']}/decision",
                            json={"action": action, "step": r["step"], "comment": comment})
                        st.session_state.flash = f"Request {r['id']}: {label.lower()} recorded."
                        st.rerun()
