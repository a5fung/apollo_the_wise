"""#793 F3: flip theme_weekly_seeds ON (operator 'ok' 2026-12-04 15:38 PT) and read it back."""
import asyncio, sys
sys.path.insert(0, "/app")
from agents.market_intelligence import db

async def main():
    before = await db.get_theme_weekly_seeds_enabled()
    await db.set_theme_weekly_seeds_enabled(True)
    after = await db.get_theme_weekly_seeds_enabled()
    print(f"theme_weekly_seeds before={before} after={after}")

asyncio.run(main())
