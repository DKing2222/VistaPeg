"""The chrome. Scaffold draws sign-in, the rail, Search, Workpeg AI, the
business switcher, the top bar and the phone layout; this file only fills
its slots. Add a page's NavItem here when you add its Route in main.py."""
from workpeg.ui import Shell, Outlet, Text, biz_url, set_color_scheme, store
from workpeg.ui.scaffold import Scaffold, NavItem, NavSection, NavFixed


class AppShell(Shell):

    async def on_mount(self):
        # VistaPeg is dark by design, whatever the device prefers.
        set_color_scheme("dark")

    def build(self):
        return Scaffold(
            NavSection(
                "Itineraries",
                NavItem("My itineraries", biz_url("/"), icon="route"),
                NavItem("New itinerary", biz_url("/create"), icon="plus"),
                NavItem("Calendar & bookings", biz_url("/calendar"),
                        icon="calendar-event"),
                NavItem("Messages", biz_url("/messages"), icon="inbox"),
                NavItem("Import & export", biz_url("/transfer"),
                        icon="arrows-exchange"),
            ),
            fixed=NavFixed(
                NavItem("My profile", biz_url("/profile"), icon="user-circle"),
            ),
            top_nav=Text(store.page_title, weight="semibold"),
            main=Outlet(),
        )
