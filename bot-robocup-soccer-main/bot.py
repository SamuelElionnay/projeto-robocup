
import math
import re
import socket
import sys

HOST, PORTA = 'localhost', 6000
TIME = sys.argv[1] if len(sys.argv) > 1 else 'Campinense'

NUM = r'[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?'
OBJ = re.compile(r'\(\(([^()]*)\)\s+([^()]*)\)')


def ang(a):
    return (a + 180) % 360 - 180


def polar(d, a):
    a = math.radians(a)
    return d * math.cos(a), d * math.sin(a)


def direction(x, y):
    return math.degrees(math.atan2(y, x))


def clamp(x, a, b):
    return max(a, min(b, x))


# ==========================================
# MAPEAMENTO DO CAMPO
# ==========================================

FLAGS = {
    'f c': (0, 0),
    'f c t': (0, -34),
    'f c b': (0, 34),
    'g l': (-52.5, 0),
    'g r': (52.5, 0)
}

for s, k in [('l', -1), ('r', 1)]:
    for v, j in [('t', -1), ('b', 1)]:
        FLAGS[f'f {s} {v}'] = (k * 52.5, j * 34)
        FLAGS[f'f g {s} {v}'] = (k * 52.5, j * 7.01)
        FLAGS[f'f p {s} {v}'] = (k * 36, j * 20.16)

    FLAGS[f'f p {s} c'] = (k * 36, 0)

for v, j in [('t', -1), ('b', 1)]:
    FLAGS[f'f {v} 0'] = (0, j * 39)

    for s, k in [('l', -1), ('r', 1)]:
        for n in range(10, 51, 10):
            FLAGS[f'f {v} {s} {n}'] = (k * n, j * 39)

for s, k in [('l', -1), ('r', 1)]:
    FLAGS[f'f {s} 0'] = (k * 57.5, 0)

    for v, j in [('t', -1), ('b', 1)]:
        for n in range(10, 31, 10):
            FLAGS[f'f {s} {v} {n}'] = (k * 57.5, j * n)


# ==========================================
# LEITURA DOS OBJETOS
# ==========================================

def objects(msg):
    out = []

    for m in OBJ.finditer(msg):
        try:
            vals = [
                float(x)
                for x in m.group(2).split()
                if re.fullmatch(NUM, x)
            ]

            if len(vals) >= 2:
                out.append((m.group(1), vals))

        except ValueError:
            pass

    return out


# ==========================================
# LOCALIZACAO INTELIGENTE
# ==========================================

def locate(obs):
    pairs = [
        (polar(v[0], v[1]), FLAGS[n])
        for n, v in obs
        if n in FLAGS
    ]

    if len(pairs) < 2:
        return None

    w = [
        1 / (1 + math.hypot(*p) / 30)
        for p, q in pairs
    ]

    total = sum(w)

    px = sum(
        t * p[0] for t, (p, q) in zip(w, pairs)
    ) / total

    py = sum(
        t * p[1] for t, (p, q) in zip(w, pairs)
    ) / total

    qx = sum(
        t * q[0] for t, (p, q) in zip(w, pairs)
    ) / total

    qy = sum(
        t * q[1] for t, (p, q) in zip(w, pairs)
    ) / total

    a = b = 0

    for t, (p, q) in zip(w, pairs):
        x, y = p[0] - px, p[1] - py
        u, v = q[0] - qx, q[1] - qy

        a += t * (x * u + y * v)
        b += t * (x * v - y * u)

    if math.hypot(a, b) < 1e-5:
        return None

    h = math.atan2(b, a)
    c, s = math.cos(h), math.sin(h)

    return (
        qx - c * px + s * py,
        qy - s * px - c * py,
        math.degrees(h)
    )


# ==========================================
# INTELIGENCIA ARTIFICIAL DO BOT
# ==========================================

class Bot:

    def __init__(self):

        self.sock = socket.socket(
            socket.AF_INET,
            socket.SOCK_DGRAM
        )

        self.sock.settimeout(15)

        self.addr = (HOST, PORTA)

        self.stamina = 8000
        self.speed = 0
        self.neck = 0

        self.params = {
            'ball_decay': .94,
            'ball_speed_max': 3.,
            'kick_power_rate': .027,
            'kickable_margin': .7,
            'player_size': .3,
            'ball_size': .085,
            'inertia_moment': 5.,
            'maxpower': 100.,
            'maxmoment': 180.
        }

        self.pose = None
        self.pose_cycle = -999
        self.last_ball = None
        self.last_seen = -999
        self.last_dir = 0
        self.cycle = 0
        self.last_action = -1
        self.mode = 'before_kick_off'
        self.moved = False

    # ======================================
    # COMUNICACAO COM O SERVIDOR
    # ======================================

    def send(self, cmd):
        self.sock.sendto(
            (cmd + '\0').encode(),
            self.addr
        )

    def action(self, cmd):
        if self.last_action != self.cycle:
            self.send(cmd)
            self.last_action = self.cycle

    def turn(self, a):
        m = self.params['maxmoment']

        giro = clamp(
            ang(a) * (
                1 + self.params['inertia_moment']
                * self.speed
            ),
            -m,
            m
        )

        self.action(f'(turn {giro:.3f})')

    def dash(self, p, a=0):
        m = self.params['maxpower']

        self.action(
            f'(dash {clamp(p, 0, m):.3f} '
            f'{clamp(a, -180, 180):.3f})'
        )

    def kick(self, p, a):
        self.action(
            f'(kick '
            f'{clamp(p, 0, self.params["maxpower"]):.3f} '
            f'{ang(a):.3f})'
        )

    # ======================================
    # REPOSICIONAMENTO
    # ======================================

    def reset(self):

        self.pose = None
        self.last_ball = None
        self.last_seen = -999

        if not self.moved:
            self.send('(move -8 0)')
            self.moved = True

    def global_to_local(self, x, y):

        px, py, h = self.pose

        return polar(
            math.hypot(x - px, y - py),
            direction(x - px, y - py) - h
        )

    # ======================================
    # TOMADA DE DECISOES
    # ======================================

    def decide(self, obs):

        if (
            self.mode == 'before_kick_off'
            or self.mode.startswith('goal_')
        ):
            self.reset()
            return

        pose = locate(obs)

        if pose:
            self.pose = pose
            self.pose_cycle = self.cycle

        fresh = (
            self.pose is not None
            and self.cycle - self.pose_cycle <= 2
        )

        ball = next(
            (v for n, v in obs if n == 'b'),
            None
        )

        # Procurar a bola

        if ball is None:
            self.turn(
                60 if self.last_dir >= 0 else -60
            )
            return

        d, view = ball[:2]

        a = ang(view + self.neck)

        self.last_dir = a

        bx, by = polar(d, a)

        # ==================================
        # PREVISAO DO MOVIMENTO DA BOLA
        # ==================================

        vx = vy = 0.

        if len(ball) >= 4:

            r = math.radians(a)
            t = math.radians(ball[3])

            vx = (
                ball[2] * math.cos(r)
                - d * t * math.sin(r)
            )

            vy = (
                ball[2] * math.sin(r)
                + d * t * math.cos(r)
            )

            vx += self.speed

        reach = (
            self.params['player_size']
            + self.params['ball_size']
            + self.params['kickable_margin']
        )

        goal = next(
            (v for n, v in obs if n == self.goal),
            None
        )

        targets = []

        # ==================================
        # CALCULAR ALVOS NO GOL ADVERSARIO
        # ==================================

        if fresh:

            for y in (-5.5, -3, 0, 3, 5.5):

                x, y = self.global_to_local(
                    self.sign * 52.5,
                    y
                )

                x, y = polar(
                    math.hypot(x, y),
                    direction(x, y) + self.neck
                )

                targets.append((x, y))

        elif goal:

            gx, gy = polar(
                goal[0],
                goal[1] + self.neck
            )

            targets = [(gx, gy)]

        # ==================================
        # IDENTIFICAR ADVERSARIOS
        # ==================================

        opponents = []

        for n, v in obs:

            if n.startswith('p ') or n == 'p':

                if n.startswith('p "' + TIME + '"'):
                    continue

                opponents.append(
                    polar(v[0], v[1] + self.neck)
                )

        # ==================================
        # ATAQUE E FINALIZACAO
        # ==================================

        if d <= reach - .04:

            if not targets:
                self.turn(
                    55 if self.last_dir >= 0 else -55
                )
                return

            # Escolher o melhor canto do gol

            def score(t):

                dx = t[0] - bx
                dy = t[1] - by

                length = max(
                    .01,
                    math.hypot(dx, dy)
                )

                ux = dx / length
                uy = dy / length

                clearance = 8.

                for ox, oy in opponents:

                    rx = ox - bx
                    ry = oy - by

                    along = rx * ux + ry * uy

                    if 0 < along < length:

                        clearance = min(
                            clearance,
                            abs(rx * uy - ry * ux)
                            - .12 * along
                        )

                return clearance - .015 * length

            tx, ty = max(targets, key=score)

            dx = tx - bx
            dy = ty - by

            length = math.hypot(dx, dy)

            shot = direction(dx, dy)

            # Detectar pressao adversaria

            pressure = min(
                (
                    math.hypot(ox - bx, oy - by)
                    for ox, oy in opponents
                ),
                default=99
            )

            # Conduzir quando houver espaco.
            # Chutar forte quando pressionado.

            if (
                length > 30
                and pressure > 4
                and abs(shot) < 35
                and self.speed < .9
            ):
                desired = 1.05

            else:
                desired = self.params['ball_speed_max']

            ux, uy = polar(desired, shot)

            ax = ux - vx
            ay = uy - vy

            # Compensar a distancia e o angulo
            # da bola para melhorar o chute.

            factor = max(
                .1,
                1
                - .25 * abs(a) / 180
                - .25 * max(
                    0,
                    d
                    - self.params['player_size']
                    - self.params['ball_size']
                ) / max(
                    .01,
                    self.params['kickable_margin']
                )
            )

            power = math.hypot(ax, ay) / (
                self.params['kick_power_rate']
                * factor
            )

            self.kick(
                power,
                direction(ax, ay)
            )

            return

        # ==================================
        # INTERCEPTACAO INTELIGENTE
        # ==================================

        best = (bx, by)

        decay = self.params['ball_decay']

        for t in range(1, 13):

            scale = sum(
                decay ** i for i in range(t)
            )

            x = bx + vx * scale
            y = by + vy * scale

            best = (x, y)

            if math.hypot(x, y) <= (
                .85 * t + reach * .75
            ):
                break

        if d < 2:
            best = (bx, by)

        target = direction(*best)

        dist = math.hypot(*best)

        # ==================================
        # MOVIMENTACAO E CONTROLE DE ENERGIA
        # ==================================

        if abs(target) > 18:

            if d < 3 and abs(target) < 100:
                self.dash(75, target)

            else:
                self.turn(target)

        else:

            power = (
                100
                if self.stamina > 2400 or d < 5
                else 65
            )

            # Frear quando estiver perto da bola

            if dist < 2.2:

                power = clamp(
                    (
                        dist
                        - reach * .65
                        - self.speed * .5
                    ) * 90,
                    25,
                    power
                )

            self.dash(
                power,
                target if abs(target) > 5 else 0
            )

    # ======================================
    # INICIAR PARTIDA
    # ======================================

    def run(self):

        self.send(
            f'(init {TIME} (version 19))'
        )

        data, self.addr = self.sock.recvfrom(65535)

        msg = data.decode(errors='ignore')

        m = re.search(
            r'\(init\s+([lr])\s+\d+\s+([^\s)]+)',
            msg
        )

        if not m:
            raise RuntimeError(msg)

        self.side = m[1]
        self.mode = m[2]

        self.sign = (
            1 if self.side == 'l' else -1
        )

        self.goal = (
            'g r' if self.sign == 1 else 'g l'
        )

        self.send('(change_view normal high)')

        if self.mode == 'before_kick_off':
            self.reset()

        # ==================================
        # PROCESSAMENTO EM TEMPO REAL
        # ==================================

        while True:

            data, addr = self.sock.recvfrom(65535)

            msg = data.decode(errors='ignore')

            if (
                msg.startswith('(server_param')
                or msg.startswith('(player_type')
            ):

                for key in self.params:

                    m = re.search(
                        r'\(' + key + r'\s+(' + NUM + r')\)',
                        msg
                    )

                    if m and msg.startswith('(server_param'):
                        self.params[key] = float(m[1])

            elif msg.startswith('(hear'):

                m = re.match(
                    r'\(hear\s+\d+\s+referee\s+([^\s)]+)',
                    msg
                )

                if m:

                    self.mode = m[1]

                    if self.mode == 'time_over':
                        return

                    if (
                        self.mode == 'before_kick_off'
                        or self.mode.startswith('goal_')
                    ):
                        self.reset()

                    else:
                        self.moved = False

            elif msg.startswith('(sense_body'):

                for key, attr in [
                    ('stamina', 'stamina'),
                    ('speed', 'speed'),
                    ('head_angle', 'neck')
                ]:

                    m = re.search(
                        r'\(' + key + r'\s+(' + NUM + r')',
                        msg
                    )

                    if m:
                        setattr(
                            self,
                            attr,
                            float(m[1])
                        )

            elif msg.startswith('(see '):

                m = re.match(
                    r'\(see\s+(\d+)',
                    msg
                )

                if m:

                    self.cycle = int(m[1])

                    self.decide(objects(msg))

            elif msg.startswith('(think'):

                self.send('(done)')


# ==========================================
# EXECUTAR CAMPINENSE V3
# ==========================================

if __name__ == '__main__':

    try:
        Bot().run()

    except (KeyboardInterrupt, socket.timeout):
        pass
