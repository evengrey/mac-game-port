extends Node
# Test harness for a ported Godot 4 game. Test packs only, never the shipped one.
#
# Polls $PORT_TEST_DIR/cmd for one line: "N ACTION X Y WAIT"
#   N       integer, larger than the previous one
#   shot    only save a capture
#   click   click at viewport position X Y, then wait WAIT seconds
#   cursor  move the game WINDOW so that X Y lies under the real mouse cursor,
#           then click there. Games that poll get_global_mouse_position() ignore
#           injected positions, and this avoids moving the user's cursor.
#   quit    ask the game to close, as the window's close button does
# After each graphical action it writes $PORT_TEST_DIR/N.png, then $PORT_TEST_DIR/N.done.

var dir := OS.get_environment("PORT_TEST_DIR")
var last := 0

func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	print("PORT_TESTER ready, viewport ", get_viewport().get_visible_rect().size)
	while dir != "":
		await get_tree().create_timer(0.1, true, false, true).timeout
		var f := FileAccess.open(dir + "/cmd", FileAccess.READ)
		if f == null:
			continue
		var parts := f.get_as_text().strip_edges().split(" ", false)
		f.close()
		if parts.size() < 2 or int(parts[0]) <= last:
			continue
		last = int(parts[0])
		await _run(parts)

func _run(parts: PackedStringArray) -> void:
	if parts[1] == "quit":
		_done()
		get_tree().root.propagate_notification(NOTIFICATION_WM_CLOSE_REQUEST)
		if get_tree().auto_accept_quit:
			get_tree().quit()
		return
	if parts[1] != "shot" and parts.size() >= 4:
		var at := Vector2(float(parts[2]), float(parts[3]))
		var to_window := get_viewport().get_screen_transform()
		if parts[1] == "cursor":
			DisplayServer.window_set_position(DisplayServer.mouse_get_position() - Vector2i(to_window * at))
			await _wait(0.3)
			var actual := get_viewport().get_mouse_position()
			if actual.distance_to(at) > 6:
				_done("Window constrained or mouse moved. Actual viewport position %s" % actual)
				return
			at = actual
		print("PORT_TESTER ", parts[1], " at ", at)
		var pos := to_window * at
		var move := InputEventMouseMotion.new()
		move.position = pos
		move.global_position = pos
		Input.parse_input_event(move)
		await _wait(0.1)
		_button(pos, true)
		await _wait(0.12) # a zero-length press is missed by games that poll once per frame
		_button(pos, false)
		await _wait(float(parts[4]) if parts.size() >= 5 else 1.0)
	if DisplayServer.get_name() != "headless":
		await RenderingServer.frame_post_draw
		if get_viewport().get_texture().get_image().save_png(dir + "/%d.png" % last) != OK:
			_done("Capture failed")
			return
	_done()

func _button(pos: Vector2, pressed: bool) -> void:
	var e := InputEventMouseButton.new()
	e.button_index = MOUSE_BUTTON_LEFT
	e.button_mask = MOUSE_BUTTON_MASK_LEFT if pressed else 0
	e.pressed = pressed
	e.position = pos
	e.global_position = pos
	Input.parse_input_event(e)

func _wait(seconds: float) -> void:
	await get_tree().create_timer(seconds, true, false, true).timeout

func _done(message := "") -> void:
	if message != "":
		FileAccess.open(dir + "/%d.error" % last, FileAccess.WRITE).store_string(message)
	FileAccess.open(dir + "/%d.done" % last, FileAccess.WRITE).store_string("ok")
