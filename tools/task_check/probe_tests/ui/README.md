# ui: widgets, ui, screen, widget and cursor clicks, keys into text fields

The queries that read the UI: `widgets` (a uGUI or UI Toolkit widget's own state), `ui` (every element on screen in
the frame drawn after a sample, whatever UI system drew it), `screen` (the frame's brightness), and the inputs that
click it: the widget click (`UiScan.Click`) and the cursor (a `cursor` input, then `<Mouse>/leftButton`). The frame
text reader (`UiOcr`) has its own family, `ocr`; here only what `ui` decides about it is tested (when the frame is
read, and that a line an element already reads isn't read twice).

Two rules say whether a widget shows, and the scenes pin both. `visible` (the `widgets` field and select, and what the
widget click takes) is a state: the object active, every Canvas up the chain enabled, its graphic
enabled, the CanvasGroups' alpha above 0.004 (UI Toolkit: displayed, its own visibility visible, the opacity above
0.004), on a canvas or panel drawn on the screen, inside the frame, and inside every RectMask2D, enabled Mask or UI
Toolkit element that clips above it (each at least in part); its colour and its size don't count. A `ui` element is
drawn: visible so, and its colour and CanvasRenderer alpha above 0.004 too, not culled by a RectMask2D, and of some
size. Both read every element of a UI Toolkit panel, the parts a control
builds inside itself too (a Slider's tracker and dragger, a ProgressBar's bar), each named by its name or, unnamed, by
its type, so a `name` wildcard such as `Vis*` also matches an unnamed part (`VisualElement`).

## The scenes (`Editor/UiScenes.cs`, written under `Made/`)

The project needs TextMeshPro's essential resources for TMP text to draw; when it has none, the builder copies them
from the package's own `TMP Essential Resources.unitypackage` into `Made/` (an import through
`AssetDatabase.ImportPackage` never finishes in `-batchmode -quit`), so TMP draws as in a game made from the template.

- **Hud**: a 960x540 frame of every kind of widget, each at a known place. On the left an Overlay canvas: TMP texts
  (one in rich text that `UiHudDriver` sets every frame, a typewriter with `maxVisibleCharacters`, one inside a panel
  that is hidden at 0.5 s and whose text changes at 1 s), legacy Texts with and without rich text, a Slider that falls
  10 a second, a filled Image that rises, a Toggle, a Scrollbar, input fields with and without text (legacy and TMP),
  dropdowns (legacy and TMP), images with and without a sprite or texture, a game's own component on an Image and on
  an object without a graphic (with a text under it), a panel that is only a CanvasGroup, a button whose first label is
  inactive, and a row of `Vis*` objects, one for each way a widget is or isn't on screen (alpha 0, 0.004 and 0.01, a
  CanvasGroup, scale 0, off the frame and half off it, outside and inside a RectMask2D, under a disabled Canvas, a
  disabled Text, a disabled Button whose Image still draws, a non-interactable Button, a CanvasGroup at 0, an inactive
  panel, a Mask that hides its own graphic, a text inside and one outside that Mask, a text under another canvas's
  box), and a row laid out by a HorizontalLayoutGroup whose first box leaves at 1 s. `Rect*` objects are placed every
  other way: turned 45 degrees, on a canvas scaled from 1920x1080, on a Screen Space - Camera canvas, on a camera canvas
  drawn into a render texture, on one whose camera is off, on world-space canvases in front of and behind the camera.
  On the right
  a UI Toolkit document (`UiToolkitHud`): a label in rich text counting frames, an image, boxes made by a background and
  by a border, a progress bar counting frames, sliders, a toggle, a dropdown, text fields with a value and with only a
  placeholder, a scroller, buttons, the `VisUitk*` ways an element is or isn't on screen (display none, visibility
  hidden, a visible child of a hidden parent, opacity 0 and 0.004, off the frame, width 0, disabled, inside and outside
  a box that clips with `overflow: hidden`), a turned box, a
  label without a name, a password field, a label inside a Box and a box that moves at 1 s; a second document on a
  panel scaled from 1920x1080, a third on a panel drawn into a render texture, and a document without panel settings.
- **Clicks**, **ClicksOld**, **ClicksNone**: the same buttons under the Input System's UI module, under the old
  `StandaloneInputModule`, and with no EventSystem. Each uGUI clickable counts its pointer events and what it fires
  (`UiClickCount`; `UiTriggerCount` for EventTrigger entries; `UiClickWatch` reads the EventSystem's selection); the UI
  Toolkit document (`UiToolkitClicks`) counts its buttons' clicks. Among them: two buttons of one name, a button off the
  frame, one not interactable, one whose Button is disabled, one fully transparent, one under a half-transparent image
  that takes the cursor's raycast (`BlockedButton` under `CoverPanel`) and one under an image that takes none (`VeiledButton`), a button that takes no selection (`NavNoneButton`), a Slider, a Slider under a
  parent that takes clicks, an InputField and a Dropdown, a UI Toolkit button that only has a `ClickEvent` callback,
  buttons clicked by what they read (two that read alike, one of them clicked by its exact text, one that can't be
  clicked, one with accents and punctuation), and scroll areas 60 px tall (a ScrollRect whose viewport is a
  RectMask2D, one whose viewport is a Mask, a UI Toolkit ScrollView), each with a button in view and one scrolled out
  of the view but still on the frame; a RectMask2D that is no scroll area with a button outside it (`PlainOutButton`)
  and a UI Toolkit box that clips with one outside it (`UClipOutButton`); a UI Toolkit button under a box that takes the
  pointer (`UCoveredButton`) and one under a box that doesn't (`UVeiledButton`).
- **TextClicks**: texts no button shows, each counting its pointer events (`UiClickCount`), under the Input System's
  UI module: a legacy Text alone (`PlayLabel`, "Play now"), a row the game builds of its own (`ShopRow`, an image with
  the TMP texts "1", "BUY RANK" and "300 PT" side by side on one line) and one text in two places (`TwiceA`, `TwiceB`,
  "Continue").
- **Gui**: a menu drawn in OnGUI (`GuiBoard`, `UiGuiBoard`): a GUI.Button at 600, 400 and a box at 780, 400, each
  120 x 40 px, whose clicks it counts by the Input System's mouse and by IMGUI's own MouseDown.
- **Keys**, **KeysNone**: text fields for keys to type into. Keys, under the Input System's UI module: a uGUI
  InputField (`KeyField`, 20, 20) and a TMP_InputField (`KeyTmpField`, 20, 70), each counting what it fires
  (`UiFieldCount`: onValueChanged, onEndEdit, onSubmit, and whether it is being edited), and a UI Toolkit TextField
  (`KeyText`, 20, 170, 200 x 30, `UiKeyText`: its value's changes, the Enter keys and the submits that reach it).
  KeysNone, with no EventSystem: the UI Toolkit field alone. In both, `KeyGame` (`UiKeyGame`) counts the A key's presses through an InputAction and
  keeps the characters the keyboards' text input gave.
- **Grey**: the camera clears to sRGB grey 64; Overlay images cover the right half with sRGB grey 192 and the top left
  corner with a white and a black box. `-uipost` turns on the camera's post-processing and a volume that doubles the
  exposure; `-uiquit` quits the game in the frame of the 1 s sample.
- **Crowd**: 300 uGUI texts and 200 UI Toolkit labels in a grid.

## The plays (`tests.py` checks every value)

- `widgets` (Hud): every field of each widget type of both systems, `visible` for each way, the rectangles of each
  placement, the selects (`component` by a base type, by a game's own type and, with a `name`, on an object or element
  above; `name`, alone finding a panel with no graphic; `text`, which a button matches through its label as the label
  itself does; `visible`), the order of the rows (siblings in the scene's order); an unnamed part of a UI Toolkit
  control is a widget named by its type; the frame shows the visible child of a hidden UI Toolkit parent.
- `ui` (Hud): which elements are on screen, their kind, source, text (a password as its mask) and rectangle; the
  selects (`kind`, `text`,
  `rect`); a select of text in a rect reads the frame and leaves a line an element reads to that element; a layout
  change made in a sample's frame is in the frame drawn after it (`ui`); at the sample (`widgets`) UI Toolkit's is
  already there (the player loop lays the panels out before LateUpdate) and uGUI's not yet (a canvas is laid out when
  it's drawn).
- `life` (Hud, `-uilife`): an object destroyed after a sample is still a widget at that sample and gone from the frame
  drawn after it; a canvas and a UI Toolkit element made in mid-play; a scene load asked for in mid-play (the frame
  that asks still holds the old scene, for `widgets` and `ui` alike; the next sample reads the new one).
- `errors` (Hud): a regex that doesn't compile, a kind that isn't one and a field that doesn't exist each give their
  line in `query_errors`; the rest of the query still reads.
- `clicks`, `clicks_old`, `clicks_none`: widget clicks (each pointer event, from the enter to the exit; uGUI's under
  either module, and with no EventSystem none, as a player's click: probe.log says so and the game's log stays clean;
  UI Toolkit's always), a click by caption (the exact text first), the misses of a button shown but disabled apart
  from those of one not shown (`inputs_missed`' why), a button scrolled out of its scroll area's view reading not
  visible until a click on it scrolls its own area to it and then lands (a uGUI area only with an EventSystem), one
  outside a mask that is no scroll area a miss, a button something that takes the pointer is drawn over a miss
  ("covered by another control"; uGUI's only where an EventSystem raycasts) and one under something that takes no
  pointer clicked, the widgets field `covered`, and cursor clicks; the Dropdown is clicked last (6 s), since its
  open list puts Unity's own full-screen `Blocker` over every other control (uGUI's only through the Input System's UI
  module; UI Toolkit's through it, or on its own with no EventSystem).
- `text_clicks` (TextClicks): a click no button takes is made on its text as shown (probe 1.7.0): the label alone and
  the row read joined ("1 BUY RANK 300 PT") each get one pointer down, up and click; the text in two places is a
  miss naming both and neither is clicked; a text nothing reads is the plain `no visible button matches it` miss.
- `text_taps` (TextClicks): the same four as taps by `{"widget": ...}` (probe 1.8.0): a tap no widget or button
  takes is made on its text as shown, as a click's is; the label alone and the row each get one pointer down, up and
  click, the text in two places is a miss naming both, and a text nothing reads is the plain `no visible widget
  matches it` miss.
- `events` (Hud, sampled every 0.1 s): shots that wait for their event (`when`): a panel going away at 0.5 s (a
  widgets `visible`), a row's box leaving at 1 s (a widgets count), the frame counter at 45 (an objects `prop:`), the
  score's text reading 690 (a ui text, 2.3 s), one asked for after its event already came (taken at its own time, 3 s);
  one whose event doesn't come within its `within` and one whose event never comes are `inputs_missed` rows of kind
  `shot_when`. Measures whose window and `at` count from an event (`since`), read by the checker's own reduction from
  the play's samples.
- `keys` (Keys, sampled every 0.1 s): an A before any focus types into no field; a widget click focuses KeyField and
  A, B, Backspace, B, 1 type `ab1`, Enter submits it and ends the edit; the same in KeyTmpField (A, B, 1, Enter); a
  cursor click focuses KeyText and A, B, 1 type `ab1`, Enter reaching it as a key and as the UI module's submit; the
  game's InputAction and its text input see every key, focused field or not.
- `keys_none` (KeysNone): the same into the UI Toolkit field through UI Toolkit's own event system.
- `gui` (Gui): a cursor click on the OnGUI box counts by the Input System's mouse, one elsewhere and one on the
  GUI.Button don't; the GUI.Button is never clicked and OnGUI gets no MouseDown (IMGUI takes the operating system's
  mouse, which the probe doesn't move or press).
- `screen`, `screen_post` (Grey): the values of known greys over rects of every kind (inverted, empty, on the edge,
  outside the frame, with fractional edges); after post-processing the camera's grey changes and the UI's doesn't.
- `quit` (Grey, `-uiquit`): what the samples of the frame the game quits in hold.
- `crowd_bare`, `crowd_ui`, `crowd` (Crowd): 500 elements, 200 rows kept with `total` and `full`; the cost of a
  sample, from the plays' real times in `probe.log`.
