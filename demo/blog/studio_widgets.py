"""
The demo's custom widget and format: React components in
static/blog/studio/components.js, which registers both.
"""

from content_studio.formats import CustomFormat
from content_studio.widgets import CustomWidget


class FediverseHandleWidget(CustomWidget):
    """A Fediverse handle such as @demo@example.social, checked as you type."""

    component = "demo.FediverseHandle"
    js = "blog/studio/components.js"


class BarFormat(CustomFormat):
    """A number as a bar, full at max."""

    component = "demo.Bar"
    js = "blog/studio/components.js"

    def __init__(self, *, max: int = 100):
        self.max = max

    def get_options(self):
        return {"max": self.max}
