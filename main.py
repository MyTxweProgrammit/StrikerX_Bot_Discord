import os
import discord
import pymupdf
import io
from datetime import date
from server import server_on
import cv2
import numpy as np
import asyncio
import os
import uuid
import tempfile
import ollama
from ollama import AsyncClient

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True

client = discord.Client(intents=intents)
Privacy_Voice_Channel_ID = 1564979389345562756
temp_channels = {}

model = "qwen2.5:0.5b"
system_prompt = '''
    You are a assistant or user help in discord. You can talk or give some advice for user anytime they want.
    You must to response them clearly and can response in every languages. Your name is StrikerX Bot
'''

def scan_paper_image(input_path: str, output_path: str) -> bool:
    img = cv2.imread(input_path)
    if img is None:
        return False

    img_area = img.shape[0] * img.shape[1]

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)
    edges = cv2.dilate(edges, None, iterations=1)

    shapes, _ = cv2.findContours(
        edges, cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )
    shapes = sorted(shapes, key=cv2.contourArea, reverse=True)

    page = None
    for shape in shapes:
        # ข้ามกรอบเล็กเกินไป
        if cv2.contourArea(shape) < img_area * 0.1:
            continue

        length = cv2.arcLength(shape, True)
        eps = 0.02 * length
        corners = cv2.approxPolyDP(shape, eps, True)
        if len(corners) == 4:
            page = corners.reshape(4, 2)
            break

    if page is None:
        return False

    total = page.sum(axis=1)
    diff = np.diff(page, axis=1)
    top_left = page[total.argmin()]
    bottom_right = page[total.argmax()]
    top_right = page[diff.argmin()]
    bottom_left = page[diff.argmax()]
    corners = np.float32([top_left, top_right, bottom_right, bottom_left])

    w, h = 800, 1100
    flat = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    matrix = cv2.getPerspectiveTransform(corners, flat)
    scan = cv2.warpPerspective(img, matrix, (w, h))

    scan = cv2.cvtColor(scan, cv2.COLOR_BGR2GRAY)
    # ลดค่า C จาก 12 เป็น 6 เพื่อไม่ให้ตัวหนังสือจางหาย
    scan = cv2.adaptiveThreshold(
        scan, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY, 21, 6
    )
    scan = scan[8:-8, 8:-8]
    cv2.imwrite(output_path, scan)
    return True

async def create_private_channel(member):
    if member.bot:
        return

    guild = member.guild
    channel_name = f"private-{member.name.lower()}"
    category = discord.utils.get(guild.categories, name=f"🔒-{member.name}")

    if not category:
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.get_role(1564494306792964097): discord.PermissionOverwrite(view_channel=True, connect=True),
            guild.get_role(1564492134952738866): discord.PermissionOverwrite(view_channel=True, connect=True),
            member: discord.PermissionOverwrite(view_channel=True, manage_channels=True, manage_permissions=True, connect=True),
        }
        category = await guild.create_category(f"🔒-{member.name}", overwrites=overwrites)
        await guild.create_text_channel(channel_name, category=category)

@client.event
async def on_ready():
    print("We have logged in as {0.user}".format(client))
    for guild in client.guilds:
        for member in guild.members:
            if not member.bot:
                await create_private_channel(member)

@client.event
async def on_member_join(member):
    role_id = 1564494948919803954
    role = member.guild.get_role(role_id)

    if not member.bot:
        await create_private_channel(member)
    
    if role is None:
        print("Can't found a role on this server.")
        return
    try:
        await member.add_roles(role)
        print("Already set the first role for user in server!")
    except discord.Forbidden:
        print("Bot don't have a high role to change it.")
    return

@client.event
async def on_message(message):
    if message.author == client.user:
        return
    if client.user in message.mentions:
        async with message.channel.typing():
            response = await AsyncClient().chat(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": message.content},
                ],
            )
            text = response["message"]["content"]
            for i in range(0, len(text), 2000):
                await message.channel.send(text[i : i + 2000])
    if message.content.startswith('-bye'):
        await message.channel.send("Goodbye! I will see you later!")
        return
    if message.content.startswith("-hello"): 
        await message.channel.send("Hey, There!")
        return
    if message.content.startswith('-help'):
        await message.channel.send("What can I help you? Please tell me.")
        return
    if message.content.startswith('-today'):
        await message.channel.send(f"Date: {date.today()}")
        return
    if message.content.startswith('-clear'):
        if message.author.guild_permissions.manage_messages:
              delete = await message.channel.purge(limit=100)
              await message.channel.send(f"Cleared {len(delete)} messages.")
        else:
            await message.channel.send("You don't have permission to do this.")
        return
    if message.content.startswith('-role') and message.author.guild_permissions.manage_messages:
        parts = message.content.split()
        if len(parts) < 3:
            await message.channel.send("Invalid Command! Use this instead `-role @User <Role_ID>`.")
            return
        if message.mentions:
            target_member = message.mentions[0]
        else:
            user_id_str = ''.join(filter(str.isdigit, parts[1]))
            if user_id_str.isdigit():
                target_member = message.guild.get_member(int(user_id_str))
            else:
                target_member = None
        if target_member is None:
            # await message.channel.send("Can't found a memberin this server!")
            target_member = await message.guild.fetch_member(int(user_id_str))

        try:
            role_id = int(parts[2])
        except ValueError:
            await message.channel.send("Role ID must be integer!")
            return
        role = message.guild.get_role(role_id)
    
        if role is None:
            await message.channel.send("Can't find a role on this server.")
            return
        try:
            roles_to_remove = [r for r in target_member.roles if r != message.guild.default_role]
            if roles_to_remove:
                await target_member.remove_roles(*roles_to_remove)
            await target_member.add_roles(role)
            await message.channel.send(f"Already increased role {role.name} to {target_member.mention}!")
        except discord.Forbidden:
            await message.channel.send("Bot don't have a high enough role to change it.")
        return
    if message.content.startswith("-paper"):
        if not message.attachments:
            await message.reply("กรุณาแนบรูปภาพกระดาษมาพร้อมกับคำสั่ง `-paper` ด้วยครับ")
            return

        attachment = message.attachments[0]
        if not attachment.content_type or not attachment.content_type.startswith("image/"):
            await message.reply("ไฟล์ที่แนบมาไม่ใช่รูปภาพครับ")
            return
        
        job_id = uuid.uuid4().hex
        input_path = os.path.join(tempfile.gettempdir(), f"input_{job_id}.jpg")
        output_path = os.path.join(tempfile.gettempdir(), f"scan_{job_id}.png")

        try:
            await attachment.save(input_path)
            success = await asyncio.to_thread(scan_paper_image, input_path, output_path)

            if not success or not os.path.exists(output_path):
                await message.reply("หาขอบกระดาษ 4 มุมไม่เจอ ลองถ่ายใหม่ให้เห็นขอบกระดาษชัดเจนและพื้นหลังตัดกับกระดาษครับ")
                return

            await message.reply(file=discord.File(output_path, filename="scan.png"))
        finally:
            for path in (input_path, output_path):
                if os.path.exists(path):
                    os.remove(path)
    if message.content.startswith('-pdf-to-image'):
        parts = message.content.split()  
        if message.attachments and message.attachments[0].filename.endswith('.pdf') and len(parts) > 1 and parts[1].isdigit():
            page = int(parts[1])
            pdf_attachment = message.attachments[0]
            pdf_filename = "temp.pdf"
            await pdf_attachment.save(pdf_filename)

            try:            
                doc = pymupdf.open(pdf_filename)
            
                if 1 <= page <= len(doc):
                    page_obj = doc[page - 1]
                    pix = page_obj.get_pixmap(dpi=300)
                    image_bytes = pix.tobytes("png")
                    image_file = discord.File(io.BytesIO(image_bytes), filename=f"output_page_{page}.png")
                    await message.channel.send(file=image_file)
                else:
                    await message.channel.send(f"This file have {len(doc)} pages. Please provide a correct number!")
            finally:
                if os.path.exists(pdf_filename):
                    os.remove(pdf_filename)           
        else:
            await message.channel.send("Please provided correct code: -pdf-to-image <number_page>")
        return

@client.event
async def on_voice_state_update(member, before, after):
    guild = member.guild

    if after.channel and after.channel.id == Privacy_Voice_Channel_ID:
        category = after.channel.category
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.get_role(1564494306792964097): discord.PermissionOverwrite(view_channel=True, connect=True),
            guild.get_role(1564492134952738866): discord.PermissionOverwrite(view_channel=True, connect=True),
            member: discord.PermissionOverwrite(view_channel=True, manage_channels=True, manage_permissions=True, connect=True),
        }
        voice_name = f"{member.display_name}'s voice room"
        new_voice = await guild.create_voice_channel(
            name=voice_name, category=category, overwrites=overwrites
        )
        await member.move_to(new_voice)
        text_name = f"{member.name}'s room"
        new_text = await guild.create_text_channel(
            name=text_name, category=category, overwrites=overwrites
        )
        
        temp_channels[new_voice.id] = new_text

    if before.channel and before.channel.id != Privacy_Voice_Channel_ID:
        if len(before.channel.members) == 0:
            if before.channel.name.startswith(f"{member.display_name}"):
                await before.channel.delete()
                if before.channel.id in temp_channels:
                    await temp_channels[before.channel.id].delete()
                    del temp_channels[before.channel.id]

server_on()

client.run(os.getenv('TOKEN'))