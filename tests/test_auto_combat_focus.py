from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from src.interaction.mouse import InputFocusError
from src.tasks.trigger.auto_combat_task import AutoCombatTask


class TestAutoCombatFocusRecovery(unittest.TestCase):
    def test_input_focus_error_keeps_task_enabled_and_retries(self):
        task = AutoCombatTask.__new__(AutoCombatTask)
        task._sync_listener = Mock()
        task._consume_skill_key = Mock()
        task._input_focus_waiting = False
        task._input_focus_retry_at = 0.0
        task._enabled = True
        task.combat = SimpleNamespace(combat_once=Mock(side_effect=InputFocusError("focus lost")))
        task.active_time = Mock(return_value=10.0)
        task.info_set = Mock()
        task.disable = Mock()
        task.tr = lambda message: message

        self.assertFalse(task.run())
        self.assertTrue(task.enabled)
        task.disable.assert_not_called()
        task.info_set.assert_called_once_with(
            "current task", "自动战斗输入暂不可用；自动战斗总开关保持启用，稍后重试。"
        )

        task.active_time.return_value = 10.5
        self.assertFalse(task.run())
        task.combat.combat_once.assert_called_once_with(raise_if_not_found=False)

        task.active_time.return_value = 11.0
        task.combat.combat_once.side_effect = None
        task.combat.combat_once.return_value = True
        self.assertIsNone(task.run())
        self.assertTrue(task.enabled)
        self.assertFalse(task._input_focus_waiting)
        self.assertEqual(task._input_focus_retry_at, 0.0)
        self.assertEqual(task.info_set.call_count, 2)
        self.assertEqual(task.info_set.call_args.args, ("current task", "自动战斗继续检测战斗状态。"))
        task.disable.assert_not_called()


if __name__ == "__main__":
    unittest.main()
