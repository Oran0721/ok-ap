"""红宝石：以弹药识别为核心的重击主 C。

结构参照涂山小玉（TushanXiaoyu）：队友各完成一次行动后轮到主 C。
打空弹药后不站着——先重击攒火印、按 E 补弹继续打；补不上才普攻收尾。
"""

from math import inf

from src.char.base_char import BaseChar, SwitchPriority
from src.image.ruby_ammo import read_ruby_ammo


class Ruby(BaseChar):
    display_name = "红宝石"
    defer_opening = True

    HEAVY_DOWN_TIME = 0.65      # 一次重击长按
    AMMO_SAMPLE_INTERVAL = 0.25
    FIRE_CLICK_INTERVAL = 0.2
    MAGAZINE_TIMEOUT = 4.0      # 弹药长时间不减少就收尾
    BURST_DURATION = 5.0
    HEAVY_MARK_COOLDOWN = 10.0  # 重击产火印的冷却（游戏内 10 秒）

    def get_switch_priority(self, current_char: BaseChar | None = None) -> int:
        """队友各完成一次行动后轮到红宝石，下一轮从她这次行动结束重新计起。"""
        return (SwitchPriority.HIGH if self.combat.allies_acted_since(self, self.last_perform_end)
                else SwitchPriority.LOW)

    def _recognize(self, image):
        ocr = self.task.executor.ocr_lib()
        return ocr.ocr(image, det=False, cls=False)[0][0]

    def _ammo_count(self, frame) -> int | None:
        return read_ruby_ammo(frame, self._recognize)

    def _log(self, message):
        """诊断日志：红宝石的每一步都记到 ok-script.log，便于定位‘站着不动’。"""
        self.logger.info(f"[Ruby] {message}")

    def do_perform(self) -> None:
        """起手技能 → 循环射击，打空后重击补弹继续打，补不上才普攻收尾。"""
        self._log("enter do_perform")
        burst_cast = self.cast_rotation()
        now = self.task.active_time()
        burst_until = now + 6.0 if burst_cast else -inf
        next_click = now
        next_sample = now
        previous_ammo = None
        last_decrease = now
        last_heavy = -inf
        shots = 0
        self._log(f"after rotation burst_cast={burst_cast}")

        for frame in self.action_frames(inf):
            now = self.task.active_time()
            if now < burst_until:
                continue  # 大招演出期间不读弹药

            # 破盾且大招就绪：开大后继续射击
            if self.state.boss.broken and self.skill_ready("r", frame=frame):
                if self.cast_skill("r"):
                    burst_until = self.task.active_time() + self.BURST_DURATION
                    previous_ammo = None
                    self._log("burst R cast -> infinite ammo")
                continue

            # 限流采样弹药
            if now >= next_sample:
                ammo = self._ammo_count(frame)
                next_sample = now + self.AMMO_SAMPLE_INTERVAL
                if ammo != previous_ammo:
                    self._log(f"ammo sample: {previous_ammo} -> {ammo}")
                if ammo is not None:
                    if ammo > 0 and (previous_ammo is None or ammo < previous_ammo):
                        last_decrease = now
                    previous_ammo = ammo

            # 还有弹药：持续射击
            if previous_ammo and previous_ammo > 0:
                if now - last_decrease >= self.MAGAZINE_TIMEOUT:
                    self._log(f"EXIT ammo stuck {previous_ammo} for {now - last_decrease:.1f}s, shots={shots}")
                    break  # 弹药长时间没变化，避免卡死
                if now >= next_click:
                    if self.task.click(down_time=self.ATTACK_DOWN_TIME) is False:
                        self._log(f"EXIT click failed, shots={shots}")
                        return
                    shots += 1
                    if shots <= 3 or shots % 12 == 0:
                        self._log(f"shot #{shots}")
                    next_click = self.task.active_time() + self.FIRE_CLICK_INTERVAL
                continue

            # 打空了：优先用现有火印（奇波/重击产出）E 补弹继续打。
            # 没火印时靠重击产一枚（游戏内 10 秒 CD），CD 没好就普攻收尾。
            fire = self.state.element_marks["fire"]
            self._log(f"magazine empty, fire={fire}, heavy_cd_left={max(0, self.HEAVY_MARK_COOLDOWN - (now - last_heavy)):.1f}")
            if fire:
                cast = self.cast_skill_once("e")
                self._log(f"refill E sent={cast.sent}")
                if cast.sent:
                    previous_ammo = None
                    last_decrease = self.task.active_time()
                    continue
            elif now - last_heavy >= self.HEAVY_MARK_COOLDOWN:
                self._log("heavy attack for fire mark")
                if not self.hold_attack(self.HEAVY_DOWN_TIME, settle=0.25):
                    self._log("EXIT heavy failed")
                    return
                last_heavy = self.task.active_time()
                if not self.wait_action(0.3):
                    self._log("EXIT wait after heavy failed")
                    return
                fire = self.state.element_marks["fire"]
                cast = self.cast_skill_once("e") if fire else None
                self._log(f"after heavy fire={fire} refill E sent={cast.sent if cast else False}")
                if cast and cast.sent:
                    previous_ammo = None
                    last_decrease = self.task.active_time()
                    continue

            # 补不上弹：普攻收尾，人一直在动，不会站着挨打
            self._log(f"EXIT normal_attack(3) finish, total shots={shots}")
            self.normal_attack(3)
            return
