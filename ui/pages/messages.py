"""Messages: what travellers wrote to the guide from an itinerary's page.

Each message is a row of this business's "vistapeg_messages" table, sent
from the "Contact the guide" dialog of a shared itinerary. The page lists
them newest first, with the unread ones marked. Opening one marks it read
and shows the whole message with the sender's details: call, email or copy
them to answer. A message can be deleted, after asking.

The sender's details are what they typed; for a signed-in sender the form
was filled in from their account, which the page notes.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Container, ConstrainedBox, Expanded,
    Spacer, Text, Icon, Button, Link, Tag, Dot, Modal, ToggleGroup,
    ToggleButton, copy, dates, on_table_change, set_title, store, toast,
    workpeg,
)

from components import EmptyState, ErrorState, LoadingState, PageHeader

MESSAGES = "vistapeg_messages"
PAGE = 100


class MessagesPage(App):
    table = State("")          # per page: a table uuid belongs to ONE business
    loading = State(True)
    error = State("")
    needs_setup = State(False)
    setting_up = State(False)
    limit = State(100)
    more = State(False)        # the window came back full
    # {"id", "name", "email", "phone", "message", "short", "tour", "read",
    #  "account", "received", "phone_href", "email_href"}
    messages = State([])
    shown = State([])
    show_filter = State("unread")
    unread_count = State(0)
    opened = State({})
    showing = State(False)
    busy = State(False)
    confirming = State(False)

    async def on_mount(self):
        store.page_title = "Messages"
        set_title("Messages")
        on_table_change(self.changed)      # register BEFORE the first await
        await self.load()

    async def changed(self, event):
        await self.load()

    async def find_table(self):
        tables = await workpeg.get_tables(MESSAGES)
        self.table = tables[0]["uuid"] if len(tables) > 0 else ""
        self.needs_setup = self.table == ""

    async def load(self):
        try:
            if self.table == "":
                await self.find_table()
            if self.table != "":
                rows = await workpeg.get_rows(self.table, limit=self.limit)
                self.more = len(rows) == self.limit
                self.read_messages(rows)
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    def read_messages(self, rows):
        # Rows come highest position first, and each new message is put on
        # top, so this is newest first.
        messages = []
        for r in rows:
            d = r["data"]
            text = d.get("message", "")
            phone = d.get("phone", "")
            digits = "".join([ch for ch in phone if ch != " "])
            email = d.get("email", "")
            messages.append({
                "id": r["id"],
                "name": d.get("name", ""),
                "email": email,
                "phone": phone,
                "message": text,
                "short": text[:120] + "..." if len(text) > 120 else text,
                "tour": d.get("tour", ""),
                "read": d.get("read", False) == True,
                "account": d.get("account", ""),
                "received": dates.format(
                    dates.to_epoch(r["created_at"][:19], "UTC"), "medium"),
                "phone_href": f"tel:{digits}" if digits != "" else "",
                "email_href": f"mailto:{email}" if email != "" else "",
            })
        self.messages = messages
        self.unread_count = len([m for m in messages if not m["read"]])
        self.filter_messages()

    def filter_messages(self):
        if self.show_filter == "unread":
            self.shown = [m for m in self.messages if not m["read"]]
        else:
            self.shown = [m for m in self.messages]

    def set_filter(self, value):
        self.show_filter = value or "unread"
        self.filter_messages()

    async def retry(self):
        self.loading = True
        await self.load()

    async def show_more(self):
        self.limit += PAGE
        await self.load()

    async def set_up(self):
        if self.setting_up or not self.needs_setup:
            return
        self.setting_up = True
        try:
            made = await workpeg.create_table({
                "name": "VistaPeg messages",
                "namespace": MESSAGES,
                "permission": "760",
                "columns": [
                    {"id": "itinerary_id", "name": "Itinerary",
                     "type": "number", "position": 1000},
                    {"id": "tour", "name": "Tour", "type": "text",
                     "position": 2000},
                    {"id": "name", "name": "Name", "type": "text",
                     "position": 3000, "required": True},
                    {"id": "email", "name": "Email", "type": "text",
                     "position": 4000},
                    {"id": "phone", "name": "Phone", "type": "text",
                     "position": 5000},
                    {"id": "message", "name": "Message", "type": "text",
                     "position": 6000, "required": True},
                    {"id": "read", "name": "Read", "type": "boolean",
                     "position": 7000},
                    {"id": "account", "name": "Signed-in account",
                     "type": "text", "position": 8000},
                ],
            })
            self.table = made["uuid"]
            self.needs_setup = False
            await self.load()
        except Exception as e:
            await self.find_table()        # someone else may have made it
            if self.table == "":
                toast(e.message, kind="danger")
        self.setting_up = False

    # --- One message ----------------------------------------------------

    async def open_message(self, message_id):
        found = next((m for m in self.messages if m["id"] == message_id),
                     None)
        if found is None:
            return
        self.opened = found
        self.showing = True
        if not found["read"]:
            await self.mark(message_id, True)

    def close_message(self):
        self.showing = False

    async def mark(self, message_id, read):
        try:
            row = await workpeg.get_row(self.table, message_id)
            # update_row replaces data whole: copy every column.
            data = {}
            for key in row["data"]:
                data[key] = row["data"][key]
            data["read"] = read
            await workpeg.update_row(self.table, message_id, {"data": data})
            await self.load()
        except Exception as e:
            toast(e.message, kind="danger")

    async def mark_unread(self):
        if self.busy:
            return
        self.busy = True
        await self.mark(self.opened["id"], False)
        self.showing = False
        self.busy = False

    def copy_phone(self):
        copy(self.opened["phone"])
        toast("Phone number copied", kind="success")

    def copy_email(self):
        copy(self.opened["email"])
        toast("Email address copied", kind="success")

    def ask_delete(self):
        self.showing = False
        self.confirming = True

    def cancel_delete(self):
        self.confirming = False

    async def delete_message(self):
        if self.busy:
            return
        self.busy = True
        try:
            await workpeg.delete_row(self.table, self.opened["id"])
            self.confirming = False
            toast("Message deleted", kind="success")
            await self.load()
        except Exception as e:
            toast(e.message, kind="danger")
        self.busy = False

    # --- Drawing --------------------------------------------------------

    def build(self):
        return Padding(
            ConstrainedBox(
                Column(
                    PageHeader(
                        "Messages",
                        "Questions travellers sent you from your "
                        "itineraries.",
                        Text("", visible=False),
                    ),
                    self.body(),
                    gap=24,
                ),
                max_width=720,
            ),
            all=24,
        )

    def body(self):
        if self.loading:
            return LoadingState("Loading your messages...")
        elif self.error != "":
            return ErrorState(
                self.error,
                Button("Try again", variant="outline-gray", icon="refresh",
                       on_click=self.retry),
            )
        elif self.needs_setup and self.setting_up:
            return EmptyState(
                "inbox", "Setting up your messages",
                "Preparing the messages list.",
                Button("Setting up...", disabled=True),
            )
        elif self.needs_setup:
            return EmptyState(
                "inbox", "Let travellers write to you",
                "Set up a messages list, and the \"Contact the guide\" "
                "dialog of every shared itinerary gets a form to send you "
                "a message. It is not set up in this business yet, or you "
                "cannot see it.",
                Button("Set up messages", icon="plus", on_click=self.set_up),
            )
        else:
            return Column(
                ToggleGroup(
                    ToggleButton(Text(f"Unread ({self.unread_count})"),
                                 value="unread"),
                    ToggleButton(Text("All"), value="all"),
                    value=self.show_filter, on_change=self.set_filter,
                    label="Show messages", size="sm",
                ),
                self.message_list(),
                Row(
                    Text(f"Showing the newest {self.limit}.",
                         variant="caption"),
                    Spacer(),
                    Button("Show more", variant="outline-gray",
                           on_click=self.show_more),
                    align="center", gap=8,
                    visible=self.more,
                ),
                Modal(self.message_body(), open=self.showing,
                      on_close=self.close_message, title="Message"),
                Modal(
                    Column(
                        Text(f"The message from "
                             f"{self.opened.get('name', '')} will be "
                             f"removed for good."),
                        Row(
                            Spacer(),
                            Button("Cancel", variant="outline-gray",
                                   on_click=self.cancel_delete),
                            self.delete_button(),
                            gap=8,
                        ),
                        gap=24,
                    ),
                    open=self.confirming, on_close=self.cancel_delete,
                    title="Delete this message?",
                ),
                gap=16,
            )

    def message_list(self):
        if len(self.messages) == 0:
            return EmptyState(
                "inbox", "No messages yet",
                "When a traveller writes to you from an itinerary's page, "
                "the message appears here.",
                Text("", visible=False),
            )
        elif len(self.shown) == 0:
            return Text("No unread messages. All caught up.",
                        variant="muted")
        else:
            return Column(*[self.message_card(m) for m in self.shown],
                          gap=8)

    def message_card(self, m):
        return Container(
            Row(
                Dot(color="var(--color-brand-secondary)",
                    visible=not m["read"]),
                Expanded(Column(
                    Row(
                        Expanded(Text(m["name"], weight="semibold")),
                        Text(m["received"], variant="caption"),
                        align="center", gap=8,
                    ),
                    Text(f"About {m['tour']}", variant="caption",
                         visible=m["tour"] != ""),
                    Text(m["short"], variant="muted"),
                    gap=4,
                )),
                Button("", icon="chevron-right", variant="ghost-gray",
                       aria_label="Open the message",
                       on_click=lambda: self.open_message(m["id"])),
                align="center", gap=16,
            ),
            variant="card", padding=16, key=f"message-{m['id']}",
        )

    def message_body(self):
        return Column(
            Row(
                Expanded(Column(
                    Text(self.opened.get("name", ""), variant="heading"),
                    Text(f"Received {self.opened.get('received', '')}",
                         variant="caption"),
                    gap=4,
                )),
                Tag(f"About {self.opened.get('tour', '')}", tone="neutral",
                    icon="route", visible=self.opened.get("tour", "") != ""),
                align="center", gap=8,
            ),
            Text(self.opened.get("message", "")),
            Container(
                Column(
                    Text("Answer", variant="label"),
                    Row(
                        Icon("phone", size=20),
                        Expanded(Link(self.opened.get("phone", ""),
                                      href=self.opened.get("phone_href",
                                                           ""))),
                        Button("", icon="copy", variant="ghost-gray",
                               size="sm", aria_label="Copy the phone number",
                               on_click=self.copy_phone),
                        align="center", gap=8,
                        visible=self.opened.get("phone_href", "") != "",
                    ),
                    Row(
                        Icon("mail", size=20),
                        Expanded(Link(self.opened.get("email", ""),
                                      href=self.opened.get("email_href",
                                                           ""))),
                        Button("", icon="copy", variant="ghost-gray",
                               size="sm",
                               aria_label="Copy the email address",
                               on_click=self.copy_email),
                        align="center", gap=8,
                        visible=self.opened.get("email_href", "") != "",
                    ),
                    Tag("Signed in when sending", tone="info",
                        icon="user-check",
                        visible=self.opened.get("account", "") != ""),
                    gap=8, align="stretch",
                ),
                variant="card", padding=16,
            ),
            Row(
                Button("Mark as unread", variant="link-gray",
                       icon="mail", on_click=self.mark_unread),
                Spacer(),
                Button("Delete", variant="ghost-gray", icon="trash",
                       error=True, on_click=self.ask_delete),
                align="center", gap=8,
            ),
            gap=16,
        )

    def delete_button(self):
        if self.busy:
            return Button("Deleting...", error=True, disabled=True)
        else:
            return Button("Delete", error=True, icon="trash",
                          on_click=self.delete_message)
