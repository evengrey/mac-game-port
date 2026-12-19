class_name Steam
extends RefCounted
# Stand-in for GodotSteam on a platform where the game did not ship the plugin.
# It tells the truth: Steam is not available. The game then follows its own
# "Steam not running" path. Do not change it to claim that Steam is running or
# that the user owns something: that would bypass a licence check.
#
# Add the methods the game calls (scripts/gdc_dump.py --names shows them).
# Anything that reads `Steam.some_signal` needs an autoload node instead,
# because static classes cannot emit signals.

static func steamInit(_a = null, _b = null) -> Dictionary:
	return {"status": 1, "verbal": "Steam is not available in this build"}

static func steamInitEx(_a = null, _b = null) -> Dictionary:
	return {"status": 1, "verbal": "Steam is not available in this build"}

static func isSteamRunning() -> bool:
	return false

static func run_callbacks() -> void:
	pass

static func getAchievement(_id) -> Dictionary:
	return {"ret": false, "achieved": false}

static func setAchievement(_id) -> bool:
	return false

static func clearAchievement(_id) -> bool:
	return false

static func storeStats() -> bool:
	return false
