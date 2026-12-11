"""My profile: the guide's signature, shown on every itinerary.

The profile is one row in this business's "vistapeg_profile" table. The page
finds the table, reads its single row, and offers set-up when it is missing.
Every state is drawn: loading, error, not set up, and the form itself.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Container, ConstrainedBox, Expanded,
    Spacer, Text, Button, Image, Avatar, Form, Field, TextInput, biz_url,
    navigate, on_table_change, set_title, store, toast, user, workpeg,
    required, email, pattern,
)

from components import EmptyState, ErrorState, LoadingState, PageHeader

# The table's own label, used to find it with get_tables(). It is not the
# peg's namespace, which comes from workpeg.json.
TABLE_NAMESPACE = "vistapeg_profile"


class ProfilePage(App):
    table = State("")          # per page: a table uuid belongs to ONE business
    row = State({})            # the profile row as the server holds it
    row_id = State(0)
    loading = State(True)
    error = State("")
    needs_setup = State(False)
    setting_up = State(False)
    saving = State(False)
    dirty = State(False)       # the guide typed something not yet saved
    name = State("")
    phone = State("")
    email_address = State("")
    photo = State("")

    async def on_mount(self):
        store.page_title = "My profile"
        set_title("My profile")
        on_table_change(self.changed)      # register BEFORE the first await
        await self.load()

    async def changed(self, event):
        await self.load()

    async def find_table(self):
        tables = await workpeg.get_tables(TABLE_NAMESPACE)
        if len(tables) > 0:
            self.table = tables[0]["uuid"]
        else:
            self.table = ""
        self.needs_setup = self.table == ""

    async def load(self):
        try:
            if self.table == "":
                await self.find_table()
            if self.table != "":
                rows = await workpeg.get_rows(self.table, limit=1)
                if len(rows) > 0:
                    self.show(rows[0])
                elif self.row_id == 0 and not self.dirty:
                    await self.prefill()
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    async def prefill(self):
        # A first visit: start from who is signed in, so the guide only
        # completes what is missing.
        me = await workpeg.me()
        self.name = me.get("name", "")
        self.email_address = user.email

    def show(self, row):
        self.row = row
        self.row_id = row["id"]
        if not self.dirty:
            self.name = row["data"].get("name", "")
            self.phone = row["data"].get("phone", "")
            self.email_address = row["data"].get("email", "")
            self.photo = row["data"].get("photo_url", "")

    async def retry(self):
        self.loading = True
        await self.load()

    async def set_up(self):
        if self.setting_up or not self.needs_setup:
            return
        self.setting_up = True
        try:
            made = await workpeg.create_table({
                "name": "VistaPeg guide profile",
                "namespace": TABLE_NAMESPACE,
                "permission": "760",
                "columns": [
                    {"id": "name", "name": "Guide name", "type": "text",
                     "position": 1000, "required": True},
                    {"id": "phone", "name": "Phone", "type": "text",
                     "position": 2000},
                    {"id": "email", "name": "Email", "type": "text",
                     "position": 3000},
                    {"id": "photo_url", "name": "Profile photo (URL)",
                     "type": "text", "position": 4000},
                ],
            })
            self.table = made["uuid"]
            self.needs_setup = False
            if self.name == "":
                await self.prefill()
        except Exception as e:
            await self.find_table()        # someone else may have made it
            if self.table == "":
                toast(e.message, kind="danger")
        self.setting_up = False

    def set_name(self, value):
        self.name = value
        self.dirty = True

    def set_phone(self, value):
        self.phone = value
        self.dirty = True

    def set_email(self, value):
        self.email_address = value
        self.dirty = True

    def set_photo(self, value):
        self.photo = value.strip()
        self.dirty = True

    async def save(self, values):
        if self.saving or self.table == "":
            return                 # the button shows the wait; this stops a
        if self.phone.strip() == "" and self.email_address.strip() == "":
            toast("Add a phone number or an email: it is how travellers "
                  "reach you.", kind="warning")
            return
        self.saving = True
        before = self.row
        # update_row replaces `data` whole, so copy every column the row
        # has (including ones this page does not know) and change yours.
        data = {}
        if self.row_id != 0:
            for key in self.row["data"]:
                data[key] = self.row["data"][key]
        data["name"] = self.name.strip()
        data["phone"] = self.phone.strip()
        data["email"] = self.email_address.strip()
        data["photo_url"] = self.photo
        try:
            if self.row_id != 0:
                saved = await workpeg.update_row(self.table, self.row_id,
                                                 {"data": data})
                self.dirty = False
                self.show(saved)
            else:
                await workpeg.add_row(self.table,
                                      {"data": data, "position": 1000})
                self.dirty = False
                rows = await workpeg.get_rows(self.table, limit=1)
                if len(rows) > 0:
                    self.show(rows[0])
            toast("Profile saved", kind="success")
        except Exception as e:
            if self.row_id != 0:
                self.dirty = False
                self.show(before)      # a failed write restores server state
            toast(e.message, kind="danger")
        self.saving = False

    def back(self):
        navigate(biz_url("/"))

    def build(self):
        return Padding(
            ConstrainedBox(
                Column(
                    PageHeader(
                        "My profile",
                        "Your signature, shown on every itinerary you share.",
                        Button("My itineraries", variant="ghost-gray",
                               icon="route", on_click=self.back),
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
            return LoadingState("Loading your profile...")
        elif self.error != "":
            return ErrorState(
                self.error,
                Button("Try again", variant="outline-gray", icon="refresh",
                       on_click=self.retry),
            )
        elif self.needs_setup and self.setting_up:
            return EmptyState(
                "user-circle", "Setting up your profile",
                "Preparing the profile for this business.",
                Button("Setting up...", disabled=True),
            )
        elif self.needs_setup:
            return EmptyState(
                "user-circle", "No profile here yet",
                "It is not set up in this business, or you cannot see it.",
                Button("Create my profile", icon="plus", on_click=self.set_up),
            )
        else:
            return Column(
                self.preview(),
                Container(self.form(), variant="card", padding=24),
                gap=24,
            )

    def preview(self):
        return Container(
            Column(
                Text("Your signature preview", variant="label"),
                Row(
                    self.avatar(),
                    Expanded(
                        Column(
                            Text(self.name, variant="heading",
                                 visible=self.name != ""),
                            Text("Your name", variant="heading",
                                 tone="muted", visible=self.name == ""),
                            Text(self.phone, variant="muted",
                                 visible=self.phone != ""),
                            Text(self.email_address, variant="muted",
                                 visible=self.email_address != ""),
                            gap=4,
                        ),
                    ),
                    align="center", gap=16,
                ),
                gap=16,
            ),
            variant="card", padding=24,
        )

    def avatar(self):
        if self.photo != "":
            return Avatar(Image(self.photo, alt="Guide photo"),
                          name=self.name, size="2xl")
        else:
            return Avatar(name=self.name, size="2xl")

    def form(self):
        return Form(
            Text("Details", variant="heading"),
            Field("name",
                  TextInput(value=self.name, on_change=self.set_name,
                            placeholder="e.g. Amani Kahindo",
                            autocomplete="name"),
                  label="Guide name",
                  validators=[required("Enter your name")]),
            Field("phone",
                  TextInput(value=self.phone, on_change=self.set_phone,
                            type="tel", placeholder="+243 970 000 000",
                            autocomplete="tel"),
                  label="Phone (international format)",
                  validators=[pattern("^$|^\\+?[0-9 ]{6,20}$",
                                      "Digits and spaces only, e.g. "
                                      "+243 970 000 000")]),
            Field("email",
                  TextInput(value=self.email_address,
                            on_change=self.set_email, type="email",
                            placeholder="you@example.com",
                            autocomplete="email"),
                  label="Email address",
                  validators=[email("This email address is not valid")]),
            Field("photo",
                  TextInput(value=self.photo, on_change=self.set_photo,
                            type="url",
                            placeholder="https://example.com/my-photo.jpg"),
                  label="Profile photo (image link)",
                  validators=[pattern("^$|^https://.+",
                                      "Use a link that starts with https://")]),
            Row(Spacer(), self.save_button()),
            on_submit=self.save,
        )

    def save_button(self):
        if self.saving:
            return Button("Saving...", disabled=True)
        else:
            return Button("Save profile", icon="check",
                          kind="submit")
