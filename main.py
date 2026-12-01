from PIL import Image, ImageChops, ImageDraw, ImageFont
import time
import random
from pathlib import Path
from math import atan2, sin, cos
from colorsys import hsv_to_rgb

#from Character import Character
from Joystick import Joystick
from Enemy import Enemy

joystick = Joystick()

assets_dir = Path(__file__).resolve().parent / "assets"

with Image.open(assets_dir / "background.png") as image:
    my_image = image.convert("RGB")

center_x = joystick.width // 2
center_y = joystick.height // 2
ship_radius = 12
max_health = 3
muzzle_distance = 19


def load_sprite(filename):
    with Image.open(assets_dir / filename) as image:
        return image.convert("RGBA")


def turret_rotations(filename):
    up = load_sprite(filename)
    return {
        "UP": up,
        "RIGHT": up.transpose(Image.Transpose.ROTATE_270),
        "DOWN": up.transpose(Image.Transpose.ROTATE_180),
        "LEFT": up.transpose(Image.Transpose.ROTATE_90),
    }


turrets = {
    False: turret_rotations("turret_up.png"),
    True: turret_rotations("turret_locked_up.png"),
}

enemy_sprites = {
    "A": load_sprite("enemy_a.png"),
    "B": load_sprite("enemy_b.png"),
}

spiral_sprites = {
    "A": load_sprite("enemy_c.png"),
    "B": load_sprite("enemy_d.png"),
}

buttons = {
    "UP": joystick.button_U,
    "DOWN": joystick.button_D,
    "LEFT": joystick.button_L,
    "RIGHT": joystick.button_R,
    "A": joystick.button_A,
    "B": joystick.button_B,
}

directions = {
    "UP":    (0, -1),
    "DOWN":  (0, 1),
    "LEFT":  (-1, 0),
    "RIGHT": (1, 0),
}

laser_colors = {"A": "#FF4855", "B": "#59CCFF"}
burst_color = "#FF9500"

screen_edges = {
    "UP":    (center_x, 0),
    "DOWN":  (center_x, joystick.height - 1),
    "LEFT":  (0, center_y),
    "RIGHT": (joystick.width - 1, center_y),
}

beam_widths = {
    laser_colors["A"]: 9,
    laser_colors["B"]: 13,
    burst_color: 9
}

beam_edge_colors = {
    laser_colors["A"]: "#B91D39",
    laser_colors["B"]: "#207AAE",
}

def beam_segment(direction, start_distance=muzzle_distance):
    dx, dy = directions[direction]
    start = (
        center_x + dx * start_distance,
        center_y + dy * start_distance,
    )
    return start, screen_edges[direction]


beam_masks = {}

for direction in directions:
    for color, width in beam_widths.items():
        mask = Image.new("L", my_image.size)
        start_distance = 0 if color == burst_color else muzzle_distance
        ImageDraw.Draw(mask).line(
            beam_segment(direction, start_distance), fill=255, width=width
        )
        beam_masks[direction, color] = mask


def laser_hits(enemy, direction, color):
    sprites = enemy_sprites if enemy.spiral_angle is None else spiral_sprites
    sprite = sprites[enemy.enemy_type]

    left, top = (round(value) for value in enemy.bounds()[:2])
    beam_area = beam_masks[direction, color].crop(
        (left, top, left + sprite.width, top + sprite.height)
    )

    overlap = ImageChops.multiply(beam_area, sprite.getchannel("A"))
    return overlap.getbbox() is not None

start_image = Image.new("RGB", my_image.size)
start_draw = ImageDraw.Draw(start_image)

start_draw.text(
    (center_x + 2, center_y - 12), "SPACE PEWPEW",
    font_size=27, fill="#08718D",
    stroke_width=2, stroke_fill="#08718D", anchor="mm",
)
start_draw.text(
    (center_x, center_y - 15), "SPACE PEWPEW",
    font_size=27, fill="#E8FCFF",
    stroke_width=1, stroke_fill="#0CBFD7", anchor="mm",
)

start_draw.text(
    (center_x, center_y + 25), "PRESS A TO START", fill="white", font_size=15, anchor="mm"
)
joystick.disp.image(start_image)

new_round = True

while True:
    if new_round:
        # A를 누르고 있으면 손을 뗄 때까지 기다린다.
        while not joystick.button_A.value:
            time.sleep(0.02)

        # A를 새로 누르면 한 판을 시작한다.
        while joystick.button_A.value:
            time.sleep(0.02)

        enemies = []
        health = max_health # 체력 개수
        score = 0 # 점수 초기화
        burst_ends_at = 0
        barrier_active = False
        next_barrier_score = 150
        game_started_at = time.monotonic()
        next_spawn_at = game_started_at + 1.2

        aim = "UP"
        previous = ["A"] # 시작할 때 누른 A로 바로 발사되는 걸 막는다.
        laser = None
        laser_ends_at = 0
        next_shot_at = 0
        last_drawn_state = None
        previous_time = game_started_at

        new_round = False

    pressed = [name for name, button in buttons.items() if not button.value]
    now = time.monotonic()

    elapsed = now - previous_time # 경과 시간
    previous_time = now

    game_elapsed = now - game_started_at
    enemy_speed = min(55, 25 + game_elapsed)
    spiral_speed = min(11, 9 + 0.10 * game_elapsed) # 나선형 - 포탑 쪽으로 좁혀오는 속도

    for enemy in enemies:
        if enemy.spiral_angle is None:
            speed = enemy_speed
            dx, dy = directions[enemy.direction]
        else:
            speed = spiral_speed
            enemy.spiral_angle += 1.2 * elapsed # 나선형 - 포탑 주위를 회전하는 속도
            dx = cos(enemy.spiral_angle)
            dy = sin(enemy.spiral_angle)

        enemy.distance -= speed * elapsed
        enemy.x = center_x + dx * enemy.distance
        enemy.y = center_y + dy * enemy.distance

    enemy_count_before_contact = len(enemies)
    enemies = [
        enemy for enemy in enemies
        if enemy.distance > ship_radius + enemy.radius
    ]
    damage = enemy_count_before_contact - len(enemies)
    if barrier_active and damage > 0:
        barrier_active = False
        damage -= 1
    health = max(0, health - damage)

    if health == 0:
        game_over_image = Image.new("RGB", my_image.size)
        game_over_draw = ImageDraw.Draw(game_over_image)

        game_over_draw.text(
            (center_x + 2, center_y - 12), "GAME OVER", 
            font_size=27, fill="#650606", 
            stroke_width=2, stroke_fill="#650606", anchor="mm"
            )
        game_over_draw.text(
            (center_x, center_y - 15), "GAME OVER", 
            font_size=27, fill="#ED7676E9", 
            stroke_width=1, stroke_fill="#D70C0C", anchor="mm"
            )
        
        game_over_draw.text(
            (center_x, center_y + 20), f"SCORE {score}",
            fill="white", font_size=20, anchor="mm",
        )
        game_over_draw.text(
            (center_x, center_y + 55), "PRESS A TO RETRY",
            fill="white", font_size=15, anchor="mm",
        )

        joystick.disp.image(game_over_image)
        new_round = True
        continue

    if now >= next_spawn_at:
        direction = random.choice(list(directions))

        spawn_x, spawn_y = screen_edges[direction]

        distance = abs(spawn_x - center_x) + abs(spawn_y - center_y)

        enemy_type = random.choice(("A", "B"))

        spiral_angle = None

        if game_elapsed >= 5 and random.random() < 0.20:
            spiral_angle = atan2(spawn_y - center_y, spawn_x - center_x)

        enemies.append(
            Enemy(
                spawn_x, spawn_y, direction, distance, enemy_type,
                spiral_angle=spiral_angle,
            )
        )

        game_elapsed = now - game_started_at
        difficulty_level = int(game_elapsed // 5)
        spawn_interval = max(0.75, 1.5 - 0.25 * difficulty_level) # 적 스폰 간격(최소 0.75)
        next_spawn_at = now + spawn_interval

    for direction in directions:
        if direction in pressed:
            aim = direction
            break

    for button_name, shot_color in laser_colors.items():
        if (
            button_name in pressed
            and button_name not in previous
            and now >= next_shot_at
        ):
            laser = (aim, shot_color)
            laser_ends_at = now + 0.15

            hit_positions = []
            survivors = []

            for enemy in enemies:
                if enemy.enemy_type == button_name and laser_hits(enemy, aim, shot_color):
                    hit_positions.append((round(enemy.x), round(enemy.y)))
                else:
                    survivors.append(enemy)

            enemies = survivors
            score += len(hit_positions) * 10

            if not hit_positions:
                next_shot_at = now + 1

            break

    if score >= 450 and burst_ends_at == 0:
        burst_ends_at = now + 2.0

    burst_active = now < burst_ends_at
    if burst_active:
        count_before_burst = len(enemies)
        enemies = [
            enemy for enemy in enemies
            if not any(
                laser_hits(enemy, direction, burst_color)
                for direction in directions
            )
        ]
        score += (count_before_burst - len(enemies)) * 10

    if score >= next_barrier_score:
        barrier_active = True
        next_barrier_score = (score // 150 + 1) * 150

    if laser is not None and now >= laser_ends_at:
        laser = None

    enemy_state = tuple(
        (
            enemy.enemy_type,
            enemy.spiral_angle is not None,
            tuple(round(value) for value in enemy.bounds()),
        )
        for enemy in enemies
    )

    cooldown_active = now < next_shot_at
    screen_state = (aim, laser, enemy_state, cooldown_active, health, score, burst_active, barrier_active)

    if screen_state != last_drawn_state:
        frame = my_image.copy()
        draw = ImageDraw.Draw(frame)

        if burst_active:
            width = beam_widths[burst_color]
            for direction in directions:
                beam = beam_segment(direction, 0)
                draw.line(beam, fill="#A83B08", width=width)
                draw.line(beam, fill=burst_color, width=width - 4)
                draw.line(beam, fill="#FFF4DA", width=3)

        if barrier_active:
            r = ship_radius + 6
            draw.ellipse(
                (center_x - r, center_y - r, center_x + r, center_y + r),
                outline="#59CCFF", width=2,
            )

        turret = turrets[cooldown_active][aim]
        frame.paste(
            turret,
            (center_x - turret.width // 2, center_y - turret.height // 2),
            turret,
        )

        if laser is not None:
            laser_direction, laser_color = laser
            beam = beam_segment(laser_direction)
            width = beam_widths[laser_color]

            draw.line(beam, fill=beam_edge_colors[laser_color], width=width)
            draw.line(beam, fill=laser_color, width=width - 4)
            draw.line(beam, fill="#F7FAFF", width=3)
            for x, y in hit_positions:
                draw.ellipse(
                    (x - 6, y - 6, x + 6, y + 6),
                    fill="white", outline=laser_color, width=2,
                )

        for enemy_type, is_spiral, enemy_box in enemy_state:
            sprites = spiral_sprites if is_spiral else enemy_sprites
            sprite = sprites[enemy_type]
            frame.paste(sprite, enemy_box[:2], sprite)

        draw.text((8, 8), "HP", fill="white")
        draw.text(
            (joystick.width - 8, 8), f"SCORE {score}",
            fill="white", font_size=14, anchor="rt",
        )

        for index in range(max_health):
            x = 28 + index * 16
            color = "#55F2AD" if index < health else "#14263B"
            draw.rectangle(
                (x, 8, x + 11, 17),
                fill=color,
                outline="#41617A",
            )
        joystick.disp.image(frame)
        last_drawn_state = screen_state

    previous = pressed
    time.sleep(0.02)