"""Only the stable branch URL shares the production Discord application."""

DEV_ORIGIN = "https://iron-gates-git-dev-tobe-l2.vercel.app"


def discord_callback(origin: str | None, configured: str) -> str:
    if origin == DEV_ORIGIN:
        return f"{DEV_ORIGIN}/auth/callback"
    return configured
