extends SceneTree


func _init() -> void:
	var main = load("res://scenes/main.tscn").instantiate()
	root.add_child(main)
	main.reset()
	var ok := true

	var before: int = main.coins.size()
	main.player_pos = main.coins[0].position - Vector2(4, 4)
	main._physics_process(0.016)
	var coin_ok: bool = main.coins.size() == before - 1
	print("coin pickup: %s (%d -> %d)" % ["PASS" if coin_ok else "FAIL", before, main.coins.size()])
	ok = ok and coin_ok

	main.coins.clear()
	main.player_pos = main.goal.position - Vector2(4, 4)
	main._physics_process(0.016)
	var win_ok: bool = main.won
	print("goal win: %s" % ["PASS" if win_ok else "FAIL"])
	ok = ok and win_ok

	main.reset()
	main.player_pos = Vector2(20, 100)
	main.player_vel = Vector2(0, 0)
	for i in 120:
		main._physics_process(0.016)
	var fall_ok: bool = main.player_pos.y < 330
	print("gravity settles on ground: %s (y=%.1f)" % ["PASS" if fall_ok else "FAIL", main.player_pos.y])
	ok = ok and fall_ok

	print("RESULT: %s" % ["ALL PASS" if ok else "FAILED"])
	quit(0 if ok else 1)
