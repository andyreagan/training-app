from . import conf


def demo(request):
    """Expose demo state to templates as ``demo``."""
    info = {"enabled": conf.enabled(), "active": getattr(request, "is_demo", False)}
    if info["active"]:
        info["username"] = conf.username()
        info["password"] = conf.password()
        info["reset_minutes"] = max(1, round(conf.seconds_until_reset() / 60))
    return {"demo": info}
