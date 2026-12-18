.PHONY: dashboard
dashboard:
	uv run python scripts/dashboard/build.py && xdg-open dashboard/index.html || true
