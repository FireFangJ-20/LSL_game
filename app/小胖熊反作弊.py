"""小胖熊反作弊：限制脚本高频 / 异常积分上报与双开互刷。

LOL哥真胆大等单机小游戏的积分由客户端上报，服务端无法重放完整对局，
因此采用“合理性校验 + 频率/收益窗口限流”的风控策略：

  1. 单局积分上限：LOL哥真胆大 60 秒理论最高分约 1.7 万，单局超过
     ``MAX_SCORE_PER_ROUND``（2 万）直接判定异常并拒绝入账；
  2. 账号维度滑动窗口：``SCORE_WINDOW_SECONDS`` 秒内最多接受
     ``MAX_SCORE_SUBMISSIONS_PER_WINDOW`` 次有效上报，且累计积分不超过
     ``MAX_SCORE_POINTS_PER_WINDOW``，阻止脚本几秒内刷上百次；
  3. IP 维度滑动窗口：同一 IP 窗口内最多接受
     ``MAX_IP_SUBMISSIONS_PER_WINDOW`` 次上报，累计积分不超过
     ``MAX_IP_POINTS_PER_WINDOW``，阻止批量注册小号绕过账号限流；
  4. 农贸市场同一对手在 ``MARKET_PAIR_WINDOW_SECONDS`` 秒内最多结算
     ``MAX_MARKET_PAIR_REWARDS`` 次胜利奖励，阻止双开互送分。

所有状态保存在内存中（重启清空），不依赖用户数据文件；模块不感知 HTTP，
通过构造函数注入时间函数方便确定性测试。
"""

import collections
import threading
import time

from .errors import ApiError

MAX_SCORE_PER_ROUND = 20_000
SCORE_WINDOW_SECONDS = 60.0
MAX_SCORE_SUBMISSIONS_PER_WINDOW = 6
MAX_SCORE_POINTS_PER_WINDOW = 40_000
MAX_IP_SUBMISSIONS_PER_WINDOW = 12
MAX_IP_POINTS_PER_WINDOW = 80_000
MAX_MARKET_PAIR_REWARDS = 5
MARKET_PAIR_WINDOW_SECONDS = 600.0


class 小胖熊反作弊:
    def __init__(self, now=None, max_score_per_round=MAX_SCORE_PER_ROUND,
                 score_window=SCORE_WINDOW_SECONDS,
                 max_submissions=MAX_SCORE_SUBMISSIONS_PER_WINDOW,
                 max_points=MAX_SCORE_POINTS_PER_WINDOW,
                 max_ip_submissions=MAX_IP_SUBMISSIONS_PER_WINDOW,
                 max_ip_points=MAX_IP_POINTS_PER_WINDOW,
                 max_market_pair_rewards=MAX_MARKET_PAIR_REWARDS,
                 market_pair_window=MARKET_PAIR_WINDOW_SECONDS):
        self._now = now or time.time
        self.max_score_per_round = max_score_per_round
        self.score_window = float(score_window)
        self.max_submissions = max_submissions
        self.max_points = max_points
        self.max_ip_submissions = max_ip_submissions
        self.max_ip_points = max_ip_points
        self.max_market_pair_rewards = max_market_pair_rewards
        self.market_pair_window = float(market_pair_window)
        self._lock = threading.Lock()
        self._scores = {}       # username -> deque[(timestamp, points)]
        self._ip_scores = {}    # client ip -> deque[(timestamp, points)]
        self._market_pairs = {} # (usernameA, usernameB) -> deque[timestamp]

    def _now_value(self, now=None):
        return self._now() if now is None else now

    @staticmethod
    def _prune(events, now, window):
        cutoff = now - window
        while events and events[0][0] <= cutoff:
            events.popleft()

    def check_score(self, username, points, client_ip="", now=None):
        """校验并登记一次待入账的积分上报；异常时抛出 ApiError。"""
        if points > self.max_score_per_round:
            raise ApiError(
                400,
                "SCORE_TOO_HIGH",
                "单局积分超出合法范围（上限 {} 分）".format(self.max_score_per_round),
            )
        now = self._now_value(now)
        with self._lock:
            user_events = self._scores.setdefault(username, collections.deque())
            self._prune(user_events, now, self.score_window)
            if (len(user_events) >= self.max_submissions
                    or sum(item[1] for item in user_events) + points > self.max_points):
                raise ApiError(429, "SCORE_RATE_LIMITED", "积分上报过于频繁，请稍后再试")
            ip_events = None
            if client_ip:
                ip_events = self._ip_scores.setdefault(client_ip, collections.deque())
                self._prune(ip_events, now, self.score_window)
                if (len(ip_events) >= self.max_ip_submissions
                        or sum(item[1] for item in ip_events) + points > self.max_ip_points):
                    raise ApiError(429, "SCORE_RATE_LIMITED", "当前网络积分上报过于频繁，请稍后再试")
            user_events.append((now, points))
            if ip_events is not None:
                ip_events.append((now, points))
        return True

    def allow_market_reward(self, winner, loser, now=None):
        """同一对玩家短时间内的胜利奖励次数限制，防止双开互刷积分。"""
        if not winner or not loser or winner == loser:
            return True
        now = self._now_value(now)
        key = tuple(sorted((winner, loser)))
        with self._lock:
            events = self._market_pairs.setdefault(key, collections.deque())
            self._prune(events, now, self.market_pair_window)
            if len(events) >= self.max_market_pair_rewards:
                return False
            events.append((now, 0))
            return True


# 兼容英文别名
AntiCheat = 小胖熊反作弊
