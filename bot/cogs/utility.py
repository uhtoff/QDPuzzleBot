import random
import sys
from datetime import datetime

import discord
from discord.ext import commands

from bot import utils

PY_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"

# !ipn: the Important Puzzle Number has been spotted. One line is picked at random.
IPN_LINES = (
    "The Important Puzzle Number has been sighted. Remain calm.",
    "26 has entered the chat.",
    "Letters of the alphabet: 26. Coincidence? Never.",
    "Everybody take a shot of 26.",
    "Somewhere, a puzzle constructor is smiling.",
    "Two. Six. Twenty-six. Write it down.",
)


class Utility(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.start_time = datetime.now().replace(microsecond=0)

    @commands.Cog.listener()
    async def on_ready(self):
        print(f"{type(self).__name__} Cog ready.")

#    @commands.command()
#    async def ping(self, ctx):
#        """*Current ping and latency of the bot*
#        **Example**: `{prefix}ping`"""
#        embed = discord.Embed()
#        before_time = time.time()
#        msg = await ctx.send(embed=embed)
#        latency = round(self.bot.latency * 1000)
#        elapsed_ms = round((time.time() - before_time) * 1000) - latency
#        embed.add_field(name="ping", value=f"{elapsed_ms}ms")
#        embed.add_field(name="latency", value=f"{latency}ms")
#        await msg.edit(embed=embed)

    @commands.command()
    async def uptime(self, ctx):
        """*Show how long the bot has been running since it last started.*

        Usage: `!uptime`
        Example: `!uptime`"""
        current_time = datetime.now().replace(microsecond=0)
        embed = discord.Embed(
            description=f"Time since I went online: {current_time - self.start_time}."
        )
        await ctx.send(embed=embed)

    @commands.command()
    async def ipn(self, ctx):
        """*Sound the alarm: the Important Puzzle Number (26) has been spotted.*

        Usage: `!ipn`
        Example: `!ipn`"""
        await ctx.send(f"🔊🚨 **IPN ALERT** 🚨🔊\n{random.choice(IPN_LINES)}")

    @commands.command()
    async def starttime(self, ctx):
        """*Show the date and time the bot last started up.*

        Usage: `!starttime`
        Example: `!starttime`"""
        embed = discord.Embed(description=f"I'm up since {self.start_time}.")
        await ctx.send(embed=embed)

    @commands.command()
    async def info_bot(self, ctx):
        """*Show bot stats and configuration: guild/user counts, prefix and software versions.*

        Usage: `!info_bot`
        Example: `!info_bot`"""
        embed = discord.Embed(title="QDPuzzleBot")
        # embed.url = f"https://top.gg/bot/{self.bot.user.id}"
        embed.set_thumbnail(url=self.bot.user.avatar)
        embed.add_field(
            name="Bot Stats",
            value=f"```py\n"
            f"Guilds: {len(self.bot.guilds)}\n"
            f"Users: {len(self.bot.users)}\n"
            f"Shards: {self.bot.shard_count}\n"
            # ctx.guild is None in a DM, where there is no shard to report --
            # reading .shard_id there killed the whole command.
            f"Shard ID: {ctx.guild.shard_id if ctx.guild else 'n/a (direct message)'}```",
            inline=False,
        )
        embed.add_field(
            name="Server Configuration",
            value=f"```\n"
            f"Prefix: {utils.config.prefix}\n"
            f"```",
            inline=False,
        )
        embed.add_field(
            name="Software Versions",
            value=f"```py\n"
            f"QDPuzzleBot: {self.bot.version}\n"
            f"discord.py: {discord.__version__}\n"
            f"Python: {PY_VERSION}```",
            inline=False,
        )
        embed.add_field(
            name="Links",
            value=f"[Invite]({self.bot.invite})",
            inline=False,
        )
        embed.set_footer(text=":jigsaw:", icon_url=self.bot.user.avatar)
        await ctx.send(embed=embed)

    @commands.command(aliases=["socials", "links", "support"])
    async def invite(self, ctx):
        """*Show the bot's invite link and social/support links.*

        Usage: `!invite`
        Example: `!invite`
        Aliases: `!socials`, `!links`, `!support`"""
        embed = discord.Embed()
        embed.description = f"[Invite]({self.bot.invite})"
        embed.set_footer(text=":biohazard: :mag_right:", icon_url=self.bot.user.avatar)
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Utility(bot))
