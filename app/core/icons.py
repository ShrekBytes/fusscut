"""SVG icon paths, copied from the prototype."""
ICONS = {
 "save": "<path d=\"M12 4v11M7 10.5l5 5 5-5M5 20h14\"/>",
 "bell": "<path d=\"M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9\"/><path d=\"M13.7 21a2 2 0 0 1-3.4 0\"/>",
 "down": "<path d=\"m6 9 6 6 6-6\"/>",
 "layers": "<path d=\"M12 4 3.5 8.5 12 13l8.5-4.5z\"/><path d=\"m3.5 12.5 8.5 4.5 8.5-4.5\"/><path d=\"m3.5 16.5 8.5 4.5 8.5-4.5\" opacity=\".55\"/>",
 "users": "<circle cx=\"9\" cy=\"8.5\" r=\"3.2\"/><path d=\"M3.5 19c.6-3 2.8-4.6 5.5-4.6s4.9 1.6 5.5 4.6\"/><path d=\"M15.5 5.6a3 3 0 0 1 0 5.8M17.5 14.7c1.6.6 2.7 2 3 4.3\"/>",
 "cal": "<rect x=\"3.5\" y=\"5\" width=\"17\" height=\"15\" rx=\"2.5\"/><path d=\"M3.5 10h17M8 3v4M16 3v4\"/>",
 "clock": "<circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M12 7v5l3 2\"/>",
 "tasks": "<path d=\"M4 6h10M4 12h10M4 18h6\"/><path d=\"m15 17 2.5 2.5L22 15\"/>",
 "chart": "<path d=\"M3 20h18M6 20v-6M11 20V6M16 20v-9M21 20V9\" />",
 "list": "<path d=\"M9 6h12M9 12h12M9 18h12\"/><circle cx=\"4.5\" cy=\"6\" r=\"1\"/><circle cx=\"4.5\" cy=\"12\" r=\"1\"/><circle cx=\"4.5\" cy=\"18\" r=\"1\"/>",
 "sliders": "<path d=\"M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1\"/><circle cx=\"15\" cy=\"6\" r=\"2\"/><circle cx=\"9\" cy=\"12\" r=\"2\"/><circle cx=\"17\" cy=\"18\" r=\"2\"/>",
 "pen": "<path d=\"M4 20h4L19 9l-4-4L4 16z\"/>",
 "x": "<path d=\"M6 6l12 12M18 6 6 18\"/>",
 "bin": "<path d=\"M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13\"/>",
 "note": "<path d=\"M4 5h16v11H9l-5 4z\"/>",
 "lock": "<rect x=\"5\" y=\"11\" width=\"14\" height=\"9\" rx=\"1.5\"/><path d=\"M8 11V8a4 4 0 0 1 8 0v3\"/>",
 "l": "<path d=\"m15 5-7 7 7 7\"/>",
 "r": "<path d=\"m9 5 7 7-7 7\"/>",
 "search": "<circle cx=\"11\" cy=\"11\" r=\"7\"/><path d=\"m20 20-4-4\"/>",
 "shield": "<path d=\"M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z\"/><path d=\"m9 12 2 2 4-4\"/>",
 "safety": '<rect x="3.5" y="6.5" width="17" height="13" rx="2.5"/><path d="M9 6.5V4.5h6v2M12 10v6M9 13h6"/>',
 "plus": "<path d=\"M12 5v14M5 12h14\"/>",
 "stationery": "<path d=\"M4 8.5 12 4l8 4.5v7L12 20l-8-4.5z\"/><path d=\"m4 8.5 8 4.5 8-4.5M12 13v7\"/>",
 "leave": "<circle cx=\"12\" cy=\"12\" r=\"3.6\"/><path d=\"M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4\"/>"
}

# an item's icon when it has no picture (Item.ICONS)
ITEM_ICONS = {
 "box": ICONS["stationery"],
 "pen": '<path d="m5 19 1-4L16.5 4.5a1.400 1.400 0 0 1 2 0l1 1a1.400 1.400 0 0 1 0 2L9 18z"/><path d="m14.5 6.5 3 3"/>',
 "notebook": '<rect x="5.5" y="3.5" width="13" height="17" rx="2"/><path d="M9 3.5v17M12 8h3.5"/>',
 "paper": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
 "envelope": '<rect x="3.5" y="6" width="17" height="12" rx="1.5"/><path d="m4 7 8 6 8-6"/>',
 "folder": '<path d="M3.5 7A1.5 1.5 0 0 1 5 5.5h4l2 2h8A1.5 1.5 0 0 1 20.5 9v8.5A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>',
 "sticky": '<path d="M4.5 4.5h15v10l-5 5h-10z"/><path d="M14.5 19.5v-5h5"/>',
 "clip": '<path d="m19 11-7.5 7.5a4.5 4.5 0 0 1-6.400-6.400L13 4.200a3 3 0 0 1 4.300 4.300l-7.800 7.800a1.5 1.5 0 0 1-2.200-2.200l7-7"/>',
 "scissors": '<circle cx="6.5" cy="17.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/><path d="M8 15.5 16 4M16 15.5 8 4"/>',
 "tissue": '<path d="M9 11c0-4 1-6.5 3-6.5s1 2 3 2 1 2.5 0 4.5"/><rect x="3.5" y="11" width="17" height="8.5" rx="1.5"/>',
 "firstaid": '<rect x="3.5" y="6.5" width="17" height="13" rx="2.5"/><path d="M9 6.5V4.5h6v2M12 10v6M9 13h6"/>',
 "calculator": '<rect x="5.5" y="3.5" width="13" height="17" rx="2"/><path d="M8.5 7.5h7M9 12h.01M12 12h.01M15 12h.01M9 16h.01M12 16h.01M15 16h.01"/>',
}
