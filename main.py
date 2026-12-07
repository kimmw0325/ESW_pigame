from PIL import Image, ImageChops, ImageDraw
import time
import random
from pathlib import Path
from math import atan2, sin, cos

#from Character import Character
from Joystick import Joystick
from Enemy import Enemy

joystick = Joystick()

assets_dir = Path(__file__).resolve().parent / "assets"

with Image.open(assets_dir / "background.png") as image: # 배경 이미지 가져오기
    my_image = image.convert("RGB")

center_x = joystick.width // 2 # 화면 중심좌표 120
center_y = joystick.height // 2 # 화면 중심좌표 120
ship_radius = 12 # 포탑의 반지름
max_health = 3 # 최대 HP
muzzle_distance = 19 # 포탑 중심에서 레이저 시작점까지의 거리


# 파일명을 받아 게임용 이미지 반환하는 함수
def load_sprite(filename):
    with Image.open(assets_dir / filename) as image:
        return image.convert("RGBA")


# 포탑의 네 방향 이미지를 생성
def turret_rotations(filename):
    up = load_sprite(filename)
    return {
        "UP": up, # 원본 사용
        "RIGHT": up.transpose(Image.Transpose.ROTATE_270), 
        "DOWN": up.transpose(Image.Transpose.ROTATE_180), 
        "LEFT": up.transpose(Image.Transpose.ROTATE_90), 
    }

turrets = {
    False: turret_rotations("turret_up.png"), # 정상 상태의 포탑 이미지
    True: turret_rotations("turret_locked_up.png"), # 발사 불가 상태의 포탑 이미지
}

# 직선형 적 A, B
enemy_sprites = {
    "A": load_sprite("enemy_a.png"),
    "B": load_sprite("enemy_b.png"),
}

# 나선형 적 A, B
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

# 적의 출현 위치이자 레이저 끝점
screen_edges = {
    "UP":    (center_x, 0),
    "DOWN":  (center_x, joystick.height - 1),
    "LEFT":  (0, center_y),
    "RIGHT": (joystick.width - 1, center_y),
}

beam_widths = {
    laser_colors["A"]: 9,
    laser_colors["B"]: 9,
    burst_color: 9
}

# 레이저 외곽선 색상
beam_edge_colors = {
    laser_colors["A"]: "#B91D39",
    laser_colors["B"]: "#207AAE",
}

# 레이저의 시작점과 끝점을 반환(방향에 따라)
def beam_segment(direction, start_distance=muzzle_distance):
    dx, dy = directions[direction]
    start = (
        center_x + dx * start_distance,
        center_y + dy * start_distance,
    )
    return start, screen_edges[direction]

# 충돌 판정용(레이저가 어떤 픽셀을 지나가는지 미리 저장해두는 것
beam_masks = {}

for direction in directions:
    for color, width in beam_widths.items(): 
        mask = Image.new("L", my_image.size)
        start_distance = 0 if color == burst_color else muzzle_distance # 특수 레이저라면 중앙 시작, 아니라면 포신 끝에서 시작
        ImageDraw.Draw(mask).line(
            beam_segment(direction, start_distance), fill=255, width=width
        )
        beam_masks[direction, color] = mask


# 적과 레이저가 충돌했는지 판단
def laser_hits(enemy, direction, color):
    sprites = enemy_sprites if enemy.spiral_angle is None else spiral_sprites # 직선형/나선형
    sprite = sprites[enemy.enemy_type] # A/B

    left, top = (round(value) for value in enemy.bounds()[:2]) # 적의 왼쪽 위 좌표 추출
    beam_area = beam_masks[direction, color].crop( # 적이 위치한 영역만 잘라냄
        (left, top, left + sprite.width, top + sprite.height)
    )

    overlap = ImageChops.multiply(beam_area, sprite.getchannel("A")) # 각 픽셀의 투명도와 곱한다.
    return overlap.getbbox() is not None # getbbox()는 0이 아닌 픽셀이 존재하면 반환한다.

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
joystick.disp.image(start_image) # 그려놓은거 화면에 출력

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

        aim = "UP" # 초기 조준 방향
        previous = ["A"] # 시작할 때 누른 A로 바로 발사되는 걸 막는다.
        laser = None
        laser_ends_at = 0
        next_shot_at = 0
        last_drawn_state = None
        previous_time = game_started_at

        new_round = False

    pressed = [name for name, button in buttons.items() if not button.value] # 현재 눌린 모든 버튼의 이름을 리스트에 저장
    now = time.monotonic()

    elapsed = now - previous_time # 직전 루프부터 현재 루프까지의 시간
    previous_time = now

    game_elapsed = now - game_started_at # 게임 시작부터 현재까지의 시간
    enemy_speed = min(55, 25 + game_elapsed) # 직선형 - 최대 55, 초기 25
    spiral_speed = min(11, 9 + 0.10 * game_elapsed) # 나선형 - 포탑 쪽으로 좁혀오는 속도

    for enemy in enemies:
        if enemy.spiral_angle is None: # 나선형 적이 아니라면
            speed = enemy_speed # 직선형 적 속도 부여
            dx, dy = directions[enemy.direction] # 출현 방향에 따른 고정 방향 벡터
        else:
            speed = spiral_speed # 나선형 적 속도 부여(중심에 접근하는 속도)
            enemy.spiral_angle += 1.2 * elapsed # 나선형 - 포탑 주위를 회전하는 속도
            dx = cos(enemy.spiral_angle)
            dy = sin(enemy.spiral_angle)

        enemy.distance -= speed * elapsed # 중심까지의 거리 감소
        enemy.x = center_x + dx * enemy.distance # 적의 새로운 x좌표 계산
        enemy.y = center_y + dy * enemy.distance # 적의 새로운 y좌표 계산

    enemy_count_before_contact = len(enemies) # 적 개수 저장
    enemies = [
        enemy for enemy in enemies
        if enemy.distance > ship_radius + enemy.radius # 포탑과 충돌하지 않은 적만 남김
    ]
    damage = enemy_count_before_contact - len(enemies) # 충돌한 적의 수만큼 데미지로 저장
    
    if barrier_active and damage > 0:
        barrier_active = False
        damage -= 1

    health = max(0, health - damage)

    # 체력 0 되면 게임 종료 화면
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
        direction = random.choice(list(directions)) # 방향 무작위 선택

        spawn_x, spawn_y = screen_edges[direction] 

        distance = abs(spawn_x - center_x) + abs(spawn_y - center_y) # 적 출현 위치 ~ 포탑 중앙

        enemy_type = random.choice(("A", "B"))

        spiral_angle = None # 기본적으로 직선형 적

        if game_elapsed >= 5 and random.random() < 0.20: # 5초 이후부터는 20% 확률로 나선형 적 생성
            spiral_angle = atan2(spawn_y - center_y, spawn_x - center_x) # 역탄젠트 함수로 초기 각도 구함

        # 생성된 적 추가
        enemies.append(
            Enemy(
                spawn_x, spawn_y, direction, distance, enemy_type,
                spiral_angle=spiral_angle,
            )
        )

        game_elapsed = now - game_started_at
        difficulty_level = int(game_elapsed // 5) # 5초마다 난이도 증가
        spawn_interval = max(0.75, 1.5 - 0.25 * difficulty_level) # 적 스폰 간격(최소 0.75)
        next_spawn_at = now + spawn_interval

    for direction in directions: # 조준 방향 결정
        if direction in pressed:
            aim = direction
            break

    for button_name, shot_color in laser_colors.items():
        if (
            button_name in pressed # 현재 버튼이 눌려있고
            and button_name not in previous # 이전 반복에서 눌려있지 않았고
            and now >= next_shot_at # 발사 가능 시각이라면 (오발 패널티 중이 아니라면)
        ):
            laser = (aim, shot_color)
            laser_ends_at = now + 0.15

            hit_positions = []
            survivors = []

            for enemy in enemies:
                if enemy.enemy_type == button_name and laser_hits(enemy, aim, shot_color):
                    hit_positions.append((round(enemy.x), round(enemy.y))) # 명중 위치를 저장(처리이펙트를 위해)
                else:
                    survivors.append(enemy) # 생존한 적들

            enemies = survivors # 최신화
            score += len(hit_positions) * 10 # 마리당 10점 점수 부여

            if not hit_positions: # 명중한 적이 없다면 1초 패널티
                next_shot_at = now + 1

            break

    if score >= 450 and burst_ends_at == 0: # 특수 레이저 발사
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

    if score >= next_barrier_score: # 보호막 부여 150점 단위로
        barrier_active = True
        next_barrier_score = (score // 150 + 1) * 150

    if laser is not None and now >= laser_ends_at: # 레이저가 존재하고, 레이저 표시 기간이 끝났다면 
        laser = None # 레이저를 더이상 표시하지 않는다

    # 모든 적의 상태를 저장해둔다
    enemy_state = tuple(
        (
            enemy.enemy_type,
            enemy.spiral_angle is not None,
            tuple(round(value) for value in enemy.bounds()),
        )
        for enemy in enemies
    )

    cooldown_active = now < next_shot_at # 현재 오발 패널티중인가
    # 화면 상태 저장.
    screen_state = (aim, laser, enemy_state, cooldown_active, health, score, burst_active, barrier_active) 

    if screen_state != last_drawn_state: # 이전 화면 상태와 달라진 경우에만 새로운 화면 렌더링
        frame = my_image.copy()
        draw = ImageDraw.Draw(frame)

        if burst_active: # 특수 레이저 그리기
            width = beam_widths[burst_color]
            for direction in directions:
                beam = beam_segment(direction, 0)
                draw.line(beam, fill="#A83B08", width=width)
                draw.line(beam, fill=burst_color, width=width - 4)
                draw.line(beam, fill="#FFF4DA", width=3)

        if barrier_active: # 베리어 그리기
            r = ship_radius + 6
            draw.ellipse(
                (center_x - r, center_y - r, center_x + r, center_y + r),
                outline="#59CCFF", width=2,
            )

        turret = turrets[cooldown_active][aim] # 포탑 방향 및 발사 가능 상태에 해당하는 이미지 부여
        frame.paste(
            turret,
            (center_x - turret.width // 2, center_y - turret.height // 2),
            turret,
        )

        if laser is not None:
            laser_direction, laser_color = laser
            beam = beam_segment(laser_direction) # 레이저 시작점과 끝점
            width = beam_widths[laser_color] # 레이저 너비

            draw.line(beam, fill=beam_edge_colors[laser_color], width=width) # 레이저 외곽선 
            draw.line(beam, fill=laser_color, width=width - 4) # 레이저 중간 영역
            draw.line(beam, fill="#F7FAFF", width=3) # 레이저의 밝은 중심선

            for x, y in hit_positions: # 제거 이펙트 부여
                draw.ellipse(
                    (x - 6, y - 6, x + 6, y + 6),
                    fill="white", outline=laser_color, width=2,
                )

        for enemy_type, is_spiral, enemy_box in enemy_state: # 적 그리기
            sprites = spiral_sprites if is_spiral else enemy_sprites
            sprite = sprites[enemy_type]
            frame.paste(sprite, enemy_box[:2], sprite)

        draw.text((8, 8), "HP", fill="white") # 체력 표시
        draw.text( # 점수 표시
            (joystick.width - 8, 8), f"SCORE {score}",
            fill="white", font_size=14, anchor="rt",
        )

        for index in range(max_health): # 최대 체력만큼 반복
            x = 28 + index * 16
            color = "#55F2AD" if index < health else "#14263B"
            draw.rectangle(
                (x, 8, x + 11, 17),
                fill=color,
                outline="#41617A",
            )
        joystick.disp.image(frame)
        last_drawn_state = screen_state

    previous = pressed # 이번 반복의 입력을 이전 입력으로 저장
    time.sleep(0.02)
