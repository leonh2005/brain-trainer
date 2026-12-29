extends Node2D

const GRAVITY := 900.0
const MOVE_SPEED := 120.0
const JUMP_VELOCITY := -330.0
const PLAYER_SIZE := Vector2(12, 16)
const SPAWN := Vector2(20, 304)
const FALL_LIMIT := 400.0

var platforms: Array[Rect2] = [
	Rect2(0, 320, 640, 40),
	Rect2(90, 280, 70, 12),
	Rect2(200, 240, 70, 12),
	Rect2(320, 200, 70, 12),
	Rect2(440, 160, 70, 12),
	Rect2(540, 120, 80, 12),
]
var goal := Rect2(580, 100, 12, 20)

var coins: Array[Rect2] = []
var coins_total := 0
var player_pos := SPAWN
var player_vel := Vector2.ZERO
var on_floor := false
var won := false
var label: Label


func _ready() -> void:
	label = Label.new()
	label.position = Vector2(8, 6)
	add_child(label)
	reset()


func reset() -> void:
	coins = [
		Rect2(300, 304, 8, 8),
		Rect2(120, 264, 8, 8),
		Rect2(230, 224, 8, 8),
		Rect2(350, 184, 8, 8),
		Rect2(470, 144, 8, 8),
		Rect2(560, 104, 8, 8),
	]
	coins_total = coins.size()
	player_pos = SPAWN
	player_vel = Vector2.ZERO
	on_floor = false
	won = false


func _physics_process(delta: float) -> void:
	if won:
		if Input.is_action_just_pressed("ui_accept"):
			reset()
		queue_redraw()
		return

	player_vel.x = Input.get_axis("ui_left", "ui_right") * MOVE_SPEED
	player_vel.y += GRAVITY * delta
	if on_floor and Input.is_action_just_pressed("ui_accept"):
		player_vel.y = JUMP_VELOCITY

	player_pos.x += player_vel.x * delta
	for p in platforms:
		if Rect2(player_pos, PLAYER_SIZE).intersects(p):
			if player_vel.x > 0:
				player_pos.x = p.position.x - PLAYER_SIZE.x
			elif player_vel.x < 0:
				player_pos.x = p.end.x
			player_vel.x = 0

	player_pos.y += player_vel.y * delta
	on_floor = false
	for p in platforms:
		if Rect2(player_pos, PLAYER_SIZE).intersects(p):
			if player_vel.y > 0:
				player_pos.y = p.position.y - PLAYER_SIZE.y
				on_floor = true
			else:
				player_pos.y = p.end.y
			player_vel.y = 0

	if player_pos.y > FALL_LIMIT:
		reset()

	var body := Rect2(player_pos, PLAYER_SIZE)
	for i in range(coins.size() - 1, -1, -1):
		if body.intersects(coins[i]):
			coins.remove_at(i)

	if coins.is_empty() and body.intersects(goal):
		won = true

	queue_redraw()


func _process(_delta: float) -> void:
	if won:
		label.text = "過關！按 Space 重新開始"
	else:
		label.text = "金幣 %d / %d    (←→ 移動, Space 跳)" % [coins_total - coins.size(), coins_total]


func _draw() -> void:
	draw_rect(Rect2(0, 0, 640, 360), Color("1d2b53"))
	for p in platforms:
		draw_rect(p, Color("83769c"))
	for c in coins:
		draw_rect(c, Color("ffec27"))
	draw_rect(goal, Color("00e436") if coins.is_empty() else Color("448a4f"))
	draw_rect(Rect2(player_pos, PLAYER_SIZE), Color("ff77a8"))
