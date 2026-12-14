# app.py - Kaizo: QR + WhatsApp machine breakdown tracker for small factories.
# Run:  ..\.venv\Scripts\streamlit run app.py --server.port 8502
import datetime as dt
import html
import os
import urllib.parse
from collections import defaultdict
from pathlib import Path

import pandas as pd
import streamlit as st

import ai_insights
import db
import help_ai
import i18n
import machine_types
import stickers

HERE = Path(__file__).parent
st.set_page_config(page_title="Kaizo", page_icon=str(HERE / "kaizo.png"), layout="centered",
                   initial_sidebar_state="collapsed")


@st.cache_resource(show_spinner=False)
def _setup_database():
    db.init()  # creates tables once per server start (online this saves ~2 s on every click)
    return True


_setup_database()

st.markdown("""
<style>
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] {display: none !important;}
header[data-testid="stHeader"] {background: transparent; height: 0;}
.block-container {padding-top: 1.2rem; max-width: 760px;}
.kz-hero {background: linear-gradient(135deg, #2A2A31, #0E0E11); border-bottom: 4px solid #FF6A00; border-radius: 22px; padding: 20px 22px;
    margin-bottom: 14px; display: flex; align-items: center; gap: 14px;}
.kz-hero img {width: 52px; height: 52px; border-radius: 14px;}
.kz-hero .kz-title {color: #FFFFFF; font-size: 27px; font-weight: 800; line-height: 1.15;}
.kz-hero .kz-sub {color: #FFB27A; font-size: 15px; margin-top: 4px;}
[data-testid="stSegmentedControl"] button, [data-testid="stButtonGroup"] button {font-size: 15px; padding: 8px 12px;}
[data-testid="stTextInput"] input, [data-testid="stNumberInput"] input {font-size: 18px; padding: 12px;}
[data-testid="stFormSubmitButton"] button {padding: 14px; min-height: 58px;}
[data-testid="stFormSubmitButton"] button p, [data-testid="stLinkButton"] p {font-size: 19px !important; font-weight: 700;}
.kz-status {border-radius: 16px; padding: 16px 20px; font-size: 21px; font-weight: 700; margin: 6px 0 14px;}
.kz-status small {display: block; font-size: 15px; font-weight: 400; margin-top: 4px;}
.kz-ok {background: #EAF3DE; color: #27500A; border: 1px solid #97C459;}
.kz-down {background: #FCEBEB; color: #791F1F; border: 1px solid #F09595;}
[data-testid="stForm"] {background: #FFFFFF; border: 1px solid #E3E8EF; border-radius: 18px; padding: 18px;}
[data-testid="stMetric"] {background: #FFFFFF; border: 1px solid #E3E8EF; border-radius: 14px; padding: 12px 14px;}
button, [data-testid="stLinkButton"] a {border-radius: 12px !important; font-weight: 600 !important;}
[role="radiogroup"] label {background: #F3F6FA; border: 1px solid #E3E8EF; border-radius: 12px;
    padding: 10px 14px; margin-bottom: 6px; width: 100%;}
[role="radiogroup"] label p {font-size: 18px;}
.kz-card {background: #FFFFFF; border: 1px solid #E3E8EF; border-radius: 14px; padding: 12px 16px;
    margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; gap: 12px;}
.kz-card .kz-name {font-weight: 700; font-size: 16px; color: #14212E;}
.kz-card .kz-detail {font-size: 13px; color: #5F6B78;}
.kz-pill {border-radius: 999px; padding: 4px 12px; font-size: 13px; font-weight: 700; white-space: nowrap;}
.kz-pill.ok {background: #EAF3DE; color: #27500A;}
.kz-pill.due {background: #FAEEDA; color: #633806;}
.kz-pill.down {background: #FCEBEB; color: #791F1F;}
</style>
""", unsafe_allow_html=True)


@st.cache_data
def _icon_data_uri() -> str:
    import base64
    small = stickers.Image.open(HERE / "kaizo.png").resize((128, 128))
    return "data:image/png;base64," + base64.b64encode(stickers.png_bytes(small)).decode()


def hero(title: str, sub: str = ""):
    st.markdown(f'<div class="kz-hero"><img src="{_icon_data_uri()}" alt="">'
                f'<div><div class="kz-title">{html.escape(title)}</div>'
                f'<div class="kz-sub">{html.escape(sub)}</div></div></div>', unsafe_allow_html=True)


def status_box(kind: str, title: str, detail: str = ""):
    small = f"<small>{html.escape(detail)}</small>" if detail else ""
    st.markdown(f'<div class="kz-status kz-{kind}">{html.escape(title)}{small}</div>', unsafe_allow_html=True)


def lang_picker(default: str) -> str:
    """Language dropdown at the top right. Remembers the choice while the page is open."""
    if st.session_state.get("lang") not in i18n.LANGS:
        st.session_state["lang"] = default if default in i18n.LANGS else "en"
    _, right = st.columns([3, 2])
    right.selectbox("Language", list(i18n.LANGS), key="lang", label_visibility="collapsed",
                    format_func=lambda c: "🌐  " + i18n.LANGS[c])
    return st.session_state["lang"]


def problem_text(lang: str, stored: str) -> str:
    return i18n.problem_label(lang, db.PROBLEMS.index(stored)) if stored in db.PROBLEMS else stored


def fmt(iso: str) -> str:
    return dt.datetime.fromisoformat(iso).strftime("%d %b, %I:%M %p")


def owner_link(f) -> str:
    return (f["app_url"] or os.environ.get("APP_URL", "")).strip()


def whatsapp_link(number: str, text: str) -> str:
    digits = "".join(c for c in (number or "") if c.isdigit())
    if len(digits) == 10:  # Indian mobile without country code
        digits = "91" + digits
    return f"https://wa.me/{digits}?text={urllib.parse.quote(text)}"


# =====================================================================
# WORKER SCREEN - opened by scanning a machine's QR sticker (?m=<id>)
# =====================================================================
def help_chat(L: str, context: str, key: str):
    """Kaizo Saathi: built-in AI help chat in the chosen language."""
    hist = st.session_state.setdefault(key, [])
    avatar = str(HERE / "kaizo.png")
    msgs = st.container()  # messages go here, so the question box always stays at the bottom
    with msgs:
        with st.chat_message("assistant", avatar=avatar):
            st.write(i18n.t(L, "help_hi"))
        for msg in hist:
            with st.chat_message(msg["role"], avatar=avatar if msg["role"] == "assistant" else "🙂"):
                st.write(msg["content"])
    q = st.chat_input(i18n.t(L, "help_ask"), key=f"{key}_input")
    if not q:
        return
    hist.append({"role": "user", "content": q})
    with msgs, st.chat_message("user", avatar="🙂"):
        st.write(q)
    with msgs, st.chat_message("assistant", avatar=avatar):
        with st.spinner("..."):
            sendable = [{"role": m["role"], "content": m["content"]} for m in hist if not m.get("offline")]
            reply = help_ai.answer(sendable, i18n.LANGS[L], context)
        if reply:
            hist.append({"role": "assistant", "content": reply})
        else:  # AI not connected: show a built-in quick guide instead
            hist[-1]["offline"] = True
            reply = (f"{i18n.t(L, 'help_offline')}\n\n"
                     f"1. 📷 QR → 2. {i18n.t(L, 'what_problem')} → 3. {i18n.t(L, 'your_name')} → "
                     f"4. {i18n.t(L, 'submit')} → 5. {i18n.t(L, 'send_wa')}\n\n"
                     f"✅ {i18n.t(L, 'fixed_q')} → QR → {i18n.t(L, 'mark_fixed')}")
            hist.append({"role": "assistant", "content": reply, "offline": True})
        st.write(reply)


def worker_page(mid: int):
    ctx = {}
    _worker_screen(mid, ctx)
    if ctx:
        st.write("")
        with st.expander(f"💬  {i18n.t(ctx['L'], 'help_title')}"):
            help_chat(ctx["L"], ctx["about"], "chat_worker")


def _worker_screen(mid: int, ctx: dict):
    m = db.machine(mid)
    f = db.factory(m["factory_id"]) if m else None
    L = lang_picker((f["worker_lang"] if f else None) or "en")
    if not m:
        st.error(i18n.t(L, "not_found"))
        return
    ob_now = db.open_breakdown(mid)
    ctx.update(L=L, about=f"A worker at factory '{f['name']}', on the page of machine '{m['name']}', "
                          f"which is currently {'DOWN (breakdown reported, waiting for fix)' if ob_now else 'running'}.")
    hero(m["name"], f"{f['name']} · Kaizo")

    flash = st.session_state.pop("flash", None)
    if flash:
        st.success(flash[0])
        st.link_button(f"📲  {i18n.t(L, 'send_wa')}", flash[1], type="primary", width="stretch")

    ob = db.open_breakdown(mid)
    if ob:
        status_box("down", f"🔴  {i18n.t(L, 'down_since', t=fmt(ob['reported_at']))}",
                   i18n.t(L, "problem_by", p=problem_text(L, ob["problem"]), n=ob["reported_by"] or "-"))
        with st.form("fix"):
            st.subheader(f"✅  {i18n.t(L, 'fixed_q')}")
            fixed_by = st.text_input(i18n.t(L, "your_name"), value=st.session_state.get("worker_name", ""))
            fix_note = st.text_input(i18n.t(L, "what_done"))
            cost = st.number_input(i18n.t(L, "cost"), min_value=0, step=100)
            done = st.form_submit_button(f"✅  {i18n.t(L, 'mark_fixed')}", type="primary", width="stretch")
        if done:
            if not fixed_by.strip():
                st.warning(i18n.t(L, "name_first"))
                return
            db.fix(ob["id"], fixed_by.strip(), fix_note.strip(), int(cost))
            hrs = db.downtime_hours(dict(ob, fixed_at=db.now()))
            msg = (f"✅ {m['name']} chalu ho gayi\nFixed by {fixed_by.strip()} at {fmt(db.now())}\n"
                   f"Downtime: {hrs:.1f} hrs\nKaam: {fix_note or '-'}\nKharcha: ₹{int(cost)}\n"
                   f"{'Dashboard: ' + owner_link(f) if owner_link(f) else ''}\n- Kaizo")
            st.session_state["flash"] = (i18n.t(L, "fixed_ok", h=f"{hrs:.1f}"), whatsapp_link(f["whatsapp"], msg))
            st.rerun()
        return

    status_box("ok", f"🟢  {i18n.t(L, 'running')}")
    with st.form("report"):
        st.subheader(f"🔴  {i18n.t(L, 'report_title')}")
        idx = st.radio(f"1️⃣  {i18n.t(L, 'what_problem')}", list(range(len(db.PROBLEMS))),
                       format_func=lambda i: i18n.problem_label(L, i))
        name = st.text_input(f"2️⃣  {i18n.t(L, 'your_name')}", value=st.session_state.get("worker_name", ""))
        with st.expander(f"📷  {i18n.t(L, 'photo')} / {i18n.t(L, 'note')}"):
            note = st.text_input(i18n.t(L, "note"))
            photo = st.file_uploader(i18n.t(L, "photo"), type=["jpg", "jpeg", "png"])
        sent = st.form_submit_button(f"3️⃣  🚨  {i18n.t(L, 'submit')}", type="primary", width="stretch")
    if sent:
        if not name.strip():
            st.warning(i18n.t(L, "name_first"))
            return
        st.session_state["worker_name"] = name.strip()
        problem = db.PROBLEMS[idx]
        db.report(mid, problem, note.strip(), photo.getvalue() if photo else None, name.strip())
        msg = (f"🔴 {m['name']} band hai\nProblem: {problem}\n{note}\n"
               f"Reported by {name.strip()} at {fmt(db.now())}\n"
               f"{'Dashboard: ' + owner_link(f) if owner_link(f) else ''}\n- Kaizo")
        st.session_state["flash"] = (i18n.t(L, "reported"), whatsapp_link(f["whatsapp"], msg))
        st.rerun()


# =====================================================================
# OWNER SCREENS
# =====================================================================
def machine_status(m, down: dict):
    ob = down.get(m["id"])
    if ob:
        return "🔴 Down", f"{ob['problem']} since {fmt(ob['reported_at'])}"
    due = db.service_due_date(m)
    if due and due <= db.today() + dt.timedelta(days=7):
        late = "OVERDUE " if due < db.today() else ""
        return "🟡 Service due", f"{late}{due.strftime('%d %b')}"
    return "🟢 Running", ""


def dashboard(f):
    if not (f["whatsapp"] or "").strip():
        st.warning("📲 Add the owner's **WhatsApp number** in ⚙️ Settings, so breakdown alerts from workers "
                   "go straight to the owner's phone.")
    bs = db.breakdowns(f["id"], 30)
    hours = sum(db.downtime_hours(b) for b in bs)
    st.subheader("Last 30 days")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Breakdowns", len(bs))
    c2.metric("Downtime", f"{hours:.0f} hrs")
    c3.metric("Est. loss", f"₹{hours * f['loss_per_hour']:,.0f}")
    c4.metric("Repair cost", f"₹{sum(b['cost'] or 0 for b in bs):,}")
    st.caption(f"Loss estimate uses ₹{f['loss_per_hour']:,} per hour of downtime (change it in Settings).")

    st.subheader("Machines right now")
    ms = db.machines(f["id"])
    down = db.open_breakdowns(f["id"])
    pill = {"🔴": "down", "🟡": "due", "🟢": "ok"}
    for m in ms:
        status, detail = machine_status(m, down)
        st.markdown(
            f'<div class="kz-card"><div><div class="kz-name">⚙️ {html.escape(m["name"])}</div>'
            f'<div class="kz-detail">{html.escape(m["type"] or "")} {("· " + html.escape(detail)) if detail else ""}'
            f'</div></div><span class="kz-pill {pill[status[0]]}">{html.escape(status)}</span></div>',
            unsafe_allow_html=True)
    if not ms:
        st.info("Add your machines in **Machines & QR stickers**.")

    if bs:
        st.subheader("Downtime by machine (hours)")
        per = defaultdict(float)
        for b in bs:
            per[b["machine_name"]] += db.downtime_hours(b)
        st.bar_chart(pd.Series(per, name="Hours").sort_values(ascending=False))

        st.subheader("Recent activity")
        for b in bs[:6]:
            state = f"fixed by {b['fixed_by']}" if b["fixed_at"] else "**still down**"
            st.write(f"- {fmt(b['reported_at'])}: **{b['machine_name']}**, {b['problem']} "
                     f"({db.downtime_hours(b):.1f} h), {state}")


@st.cache_data(show_spinner=False)
def sticker_files(items: tuple, factory_name: str, app_url: str):
    """Make sticker images + PDF once, then reuse them (keeps the page fast)."""
    images = [stickers.sticker(name, factory_name, stickers.machine_link(app_url, mid)) for mid, name in items]
    return [stickers.png_bytes(i) for i in images], stickers.pdf_bytes(images)


@st.cache_data(show_spinner=False)
def poster_pdf(factory_name: str) -> bytes:
    return stickers.pdf_bytes([stickers.worker_poster(factory_name)])


def machines_page(f):
    st.subheader("Machines & QR stickers")
    app_url = st.text_input(
        "App link that the QR codes open",
        value=f["app_url"] or os.environ.get("APP_URL", "") or stickers.local_app_url(),
        help="For a demo on the same Wi-Fi, keep the laptop address. "
             "When the app is online, put the online link here and re-print stickers.",
    )
    if app_url != f["app_url"]:
        db.update_factory(f["id"], app_url=app_url)

    with st.expander("➕ Add a machine", expanded=not db.machines(f["id"])):
        # The type list sits outside the form so the suggested service days update when you pick a type.
        choice = st.selectbox("Machine type", machine_types.OPTIONS, index=None,
                              placeholder="Pick a type (start typing to search)...", key="mtype_choice")
        with st.form("add_machine", clear_on_submit=True):
            name = st.text_input("Machine name (e.g. Lathe 4, Welding Robot 1)")
            custom = ""
            if choice == machine_types.OTHER:
                custom = st.text_input("Type the machine type")
            last = st.date_input("Last service date", value=db.today())
            suggested = machine_types.DAYS.get(choice, 90)
            every = st.number_input("Service every (days)", min_value=7, value=suggested, step=7,
                                    help="Suggested for this type. Change it if the maker's manual says otherwise.")
            if st.form_submit_button("Add machine"):
                mtype = custom.strip() if choice == machine_types.OTHER else machine_types.TYPE_NAME.get(choice, "")
                if not name.strip():
                    st.warning("Enter a machine name.")
                elif not mtype:
                    st.warning("Pick a machine type (or choose 'Other' and type it).")
                else:
                    db.add_machine(f["id"], name.strip(), mtype, last.isoformat(), int(every))
                    st.rerun()

    ms = db.machines(f["id"])
    if not ms:
        st.info("No machines yet.")
        return

    items = tuple((m["id"], m["name"]) for m in ms)
    pngs, pdf = sticker_files(items, f["name"], app_url)
    c1, c2 = st.columns(2)
    c1.download_button("🖨️ Download all stickers (PDF)", pdf, width="stretch",
                       file_name=f"{f['name']}-stickers.pdf", mime="application/pdf", type="primary")
    c2.download_button("📋 Download worker poster (PDF)", poster_pdf(f["name"]), width="stretch",
                       file_name=f"{f['name']}-worker-poster.pdf", mime="application/pdf")

    for m, png in zip(ms, pngs):
        st.divider()
        left, right = st.columns([1, 2])
        left.image(png, width=160)
        due = db.service_due_date(m)
        right.markdown(f"**{m['name']}** · {m['type'] or '-'}\n\n"
                       f"Last service: {m['last_service'] or '-'} · Next due: {due or '-'}")
        right.caption(stickers.machine_link(app_url, m["id"]))
        b1, b2 = right.columns(2)
        if b1.button("🔧 Serviced today", key=f"svc{m['id']}"):
            db.mark_serviced(m["id"])
            st.rerun()
        if b2.button("🗑️ Delete", key=f"del{m['id']}"):
            db.delete_machine(m["id"])
            st.rerun()


def history_page(f):
    st.subheader("Breakdown history")
    days = st.selectbox("Period", [7, 30, 90, 365], index=1, format_func=lambda d: f"Last {d} days")
    bs = db.breakdowns(f["id"], days)
    if not bs:
        st.info("No breakdowns in this period. 🎉")
        return
    st.dataframe(pd.DataFrame([{
        "Machine": b["machine_name"], "Problem": b["problem"], "Reported": fmt(b["reported_at"]),
        "By": b["reported_by"], "Fixed": fmt(b["fixed_at"]) if b["fixed_at"] else "🔴 still down",
        "Downtime (h)": round(db.downtime_hours(b), 1), "Work done": b["fix_note"], "Cost ₹": b["cost"] or 0,
    } for b in bs]), hide_index=True)
    photos = [b for b in bs if b["photo"]]
    if photos:
        st.subheader("Photos")
        for b in photos:
            st.image(b["photo"], caption=f"{b['machine_name']}, {fmt(b['reported_at'])}", width=250)


def data_for_ai(f) -> str:
    bs = db.breakdowns(f["id"], 30)
    lines = [f"Factory: {f['name']}. Estimated loss per hour of downtime: Rs {f['loss_per_hour']}.",
             f"Today: {db.today()}.", "", "Machines:"]
    for m in db.machines(f["id"]):
        mine = [b for b in bs if b["machine_id"] == m["id"]]
        lines.append(f"- {m['name']} ({m['type']}): {len(mine)} breakdowns, "
                     f"{sum(db.downtime_hours(b) for b in mine):.1f} h down, last service {m['last_service']}, "
                     f"next service due {db.service_due_date(m)}")
    lines += ["", "Breakdowns (last 30 days):"]
    for b in bs:
        lines.append(f"- {b['reported_at']} {b['machine_name']}: {b['problem']}"
                     f"{' - ' + b['note'] if b['note'] else ''}; {db.downtime_hours(b):.1f} h; "
                     f"fix: {b['fix_note'] or 'not fixed yet'}; cost Rs {b['cost'] or 0}")
    return "\n".join(lines)


def ai_page(f):
    st.subheader("🤖 AI weekly report")
    st.write("The AI reads the last 30 days of breakdowns and tells the owner what to fix first.")
    if st.button("Generate report", type="primary"):
        with st.spinner("Reading your machine history..."):
            st.session_state[f"report{f['id']}"] = ai_insights.weekly_report(data_for_ai(f), f["language"])
    report = st.session_state.get(f"report{f['id']}")
    if report:
        st.markdown(report)
        st.link_button("📲 Send to owner on WhatsApp", whatsapp_link(f["whatsapp"], report))
    with st.expander("See the data the AI reads"):
        st.text(data_for_ai(f))


def settings_page(f):
    st.subheader("Factory settings")
    with st.form("settings"):
        name = st.text_input("Factory name", f["name"])
        owner = st.text_input("Owner name", f["owner"])
        wa = st.text_input("Owner WhatsApp number", f["whatsapp"], placeholder="9876543210")
        loss = st.number_input("Loss per hour when a machine is down (₹)", min_value=0,
                               value=int(f["loss_per_hour"]), step=100)
        langs = ["English", "Hinglish (Hindi + English)", "Hindi", "Marathi", "Gujarati", "Tamil", "Telugu", "Kannada", "Bengali", "Punjabi", "Malayalam", "Odia"]
        lang = st.selectbox("AI report language", langs, index=langs.index(f["language"]) if f["language"] in langs else 0)
        codes = list(i18n.LANGS)
        wl = f["worker_lang"] if f["worker_lang"] in codes else "en"
        wlang = st.selectbox("Worker screen language (workers can still change it)", codes,
                             index=codes.index(wl), format_func=lambda c: i18n.LANGS[c])
        if st.form_submit_button("Save", type="primary"):
            db.update_factory(f["id"], name=name, owner=owner, whatsapp=wa, loss_per_hour=int(loss),
                              language=lang, worker_lang=wlang)
            st.success("Saved")
            st.rerun()

    st.caption(f"Factory ID: **{f['id']}** (the owner needs this ID and the PIN to log in)")

    st.subheader("Change owner PIN")
    with st.form("pin", clear_on_submit=True):
        new_pin = st.text_input("New PIN (4-8 digits)", type="password")
        again = st.text_input("Type it again", type="password")
        if st.form_submit_button("Change PIN"):
            if not (new_pin.isdigit() and 4 <= len(new_pin) <= 8):
                st.warning("PIN must be 4 to 8 digits.")
            elif new_pin != again:
                st.warning("The two PINs don't match.")
            else:
                db.set_pin(f["id"], new_pin)
                st.success("PIN changed. Tell the owner the new PIN.")


def owner_help_page(f):
    L = lang_picker(f["worker_lang"] or "en")
    st.subheader(f"💬 {i18n.t(L, 'help_title')}")
    help_chat(L, f"The owner or manager of factory '{f['name']}', logged in to the owner screens.", "chat_owner")


def login_screen():
    L = lang_picker("en")
    hero("Kaizo", i18n.t(L, "tagline"))
    with st.form("login"):
        st.subheader(f"🔐  {i18n.t(L, 'owner_login')}")
        fid = st.number_input(i18n.t(L, "factory_id"), min_value=1, step=1)
        pin = st.text_input(i18n.t(L, "pin"), type="password")
        go = st.form_submit_button(i18n.t(L, "login"), type="primary", width="stretch")
    if go:
        result = db.login(int(fid), pin)
        if result == "ok":
            st.session_state["auth_fid"] = int(fid)
            st.rerun()
        elif result == "locked":
            st.error(f"🔒 Too many wrong PINs. Try again after {db.LOCK_MINUTES} minutes. "
                     f"/ Bahut baar galat PIN. {db.LOCK_MINUTES} minute baad try karein.")
        else:
            st.error(i18n.t(L, "wrong"))
    st.info(f"👷  {i18n.t(L, 'workers_note')}")


def owner_app():
    fid = st.session_state.get("auth_fid")
    if not fid or not db.factory(fid):
        login_screen()
        return
    f = db.factory(fid)
    pages = {"📊 Home": dashboard, "🏷️ Machines & QR": machines_page, "📜 History": history_page,
             "🤖 AI report": ai_page, "⚙️ Settings": settings_page, "💬 Help": owner_help_page}
    if st.session_state.get("page") not in pages:
        st.session_state["page"] = "📊 Home"
    hero(f["name"], "Kaizo · Fewer breakdowns, every day.")
    st.segmented_control("Menu", list(pages), key="page", label_visibility="collapsed")
    page = st.session_state.get("page") or "📊 Home"  # clicking the selected button again un-selects it
    pages[page](f)
    st.divider()
    if st.button("🚪 Log out"):
        for k in ("auth_fid", "page"):
            st.session_state.pop(k, None)
        st.rerun()


if "m" in st.query_params:
    try:
        worker_page(int(st.query_params["m"]))
    except ValueError:
        st.error("This QR code is not valid.")
else:
    owner_app()
