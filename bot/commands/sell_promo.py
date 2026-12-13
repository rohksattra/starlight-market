import discord
from discord import app_commands
from discord.ext import commands
from core.tenant import GameContext


class SellPromoCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="p-promo", description="Generate a copy-paste sell message from your personal bank items")
    @app_commands.describe()
    async def sell_promo(self, interaction: discord.Interaction) -> None:
        """Generate a sell promotion message from user's personal bank items."""
        from core.bot import get_context
        ctx = get_context(interaction.guild.id) if interaction.guild else None
        user_id = interaction.user.id
        view = SellPromoView(ctx, user_id)
        await interaction.response.send_message(view=view, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SellPromoCommands(bot))