# UI elements and interaction

## Focus on the task, not the widget

**Focus on the task, not the widget.** Where practical, describe what the reader should accomplish rather than the specific click or gesture — it keeps procedures useful even if the UI changes.

- Recommended: `Refresh the page.`
- Recommended: `Click Refresh.` (when the audience needs that level of detail)

**Format UI element names in bold.** Bold the visible name of any button, menu, dialog, window, checkbox, or other named element (use `**` in Markdown or `<b>` in HTML, not code font, unless the name also qualifies for code font). Don't bold a product or feature name unless it's literally the label shown on the element.

- Recommended: `In the New project window, select the New activity checkbox, and then click Next.`

**Use sentence case for labels**, even if the UI shows the label in all caps or the casing is inconsistent across elements you're citing together.

**Don't verb the UI.** Don't turn an element name into an English verb or noun standing in for an instruction.

- Recommended: `In the Name field, enter an account name.`
- Not recommended: `Name the account.`

**Use precise terms for containers.** A *window* is a full application window (or a modular, closeable element like an IDE tool window). A *page* is a web page or console subpage. A *dialog* is a smaller, detached window in front of the main one. A *pane* (or *panel*) is a rectangular region tightly coupled to the surrounding UI — don't call it a window, section, or area. A *section* is a labeled grouping of controls within a window, pane, or panel.

**Menus.** Refer to items in a menu as *commands*, not "choices" or "options." Use "the LABEL menu" and phrasing like "In the File menu, select Open." You can compress a menu path with angle brackets (`View > Tools > Developer Tools`), but bold the whole sequence as one unit, add a nonbreaking space before each bracket, and wrap each bracket in a span with an `aria-label="and then"` so screen readers don't read it as "greater than." Angle-bracket notation is for menu paths only — don't use it to string together different kinds of UI elements. Use *navigation menu*, not "navigation bar/pane/panel/window."

**Buttons and icons.** Refer to a button by its label, not "the ... button." For an icon-only button, use the tooltip name preceded by the icon, and check the element's ARIA attributes if you're unsure of its name. Drop a trailing ellipsis from a button label. Avoid directional language ("above," "the left panel") since it doesn't localize or read well with assistive tech — name the element or add a screenshot instead.

- Recommended: `Click Add.`
- Not recommended: `Click the icon.`

**Specific element terms:**
- *Tab* — "the LABEL tab."
- *Text box* — "box" in general usage ("the Owner box"), but "field" in Google Cloud and Workspace docs.
- *List box / combo box / spin box* — "the LABEL list/box"; use "select" for list boxes, "type or select" for combo boxes, "enter" for spin boxes.
- *Checkbox* — "the LABEL checkbox"; prefer "select"/"clear" over "check"/"uncheck," and describe state as "selected"/"not selected."
- *Radio button* — refer to it by its own label or by the group's label.
- *Expander arrow* — not "zippy" or "expando."
- *Toggle* — not a verb; describe the resulting action ("click the Wi-Fi toggle" to turn it on).

**Keyboard keys.** Wrap key presses in a `kbd` element (or monospace in non-HTML markup). Capitalize letter keys ("press Control+S," not "Control+s"). Spell out modifier key names (Command, Control, Option, Shift) instead of using symbols, and format combinations as `MODIFIER+KEY`. For cross-platform shortcuts, give the Windows/Linux form first and the macOS form in parentheses. Use "press" for triggering a shortcut and "enter"/"type" for typing text.

**Prepositions.** Use "in" for dialogs, fields, lists, menus, panes, and windows; use "on" for pages, tabs, and toolbars.

## Full guide

https://developers.google.com/style/ui-elements
