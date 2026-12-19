"""自包含绘本风安全 SVG 生成器：象形字演变图元 + 12 周科普/习惯主题插画。

全部输出严格使用白名单 SVG 基础几何元素，不含脚本、事件属性或外部资源链接，
可直接嵌入 flash_card.evolution[].svg 或作为 courses/<pack_id>/media/*.svg 静态图片课使用。
"""
from __future__ import annotations

from xml.sax.saxutils import escape

# 象形字内联 SVG 模板（viewBox="0 0 100 100"）：覆盖自然、人体、动物、植物、生活、动作与形容
_HANZI_PICTO: dict[str, tuple[str, str]] = {
    # L1 (24)
    "日": (
        '<circle cx="50" cy="50" r="24" fill="#ffd75e" stroke="#e09020" stroke-width="5"/>'
        '<g stroke="#ffaa33" stroke-width="5" stroke-linecap="round">'
        '<line x1="50" y1="10" x2="50" y2="20"/><line x1="50" y1="80" x2="50" y2="90"/>'
        '<line x1="10" y1="50" x2="20" y2="50"/><line x1="80" y1="50" x2="90" y2="50"/>'
        '<line x1="22" y1="22" x2="29" y2="29"/><line x1="71" y1="71" x2="78" y2="78"/>'
        '<line x1="78" y1="22" x2="71" y2="29"/><line x1="29" y1="71" x2="22" y2="78"/></g>',
        '<circle cx="50" cy="50" r="30" fill="none" stroke="#8f5d2c" stroke-width="7"/>'
        '<circle cx="50" cy="50" r="6" fill="#8f5d2c"/>',
    ),
    "月": (
        '<path d="M64 14 C36 18 22 38 24 58 C26 78 44 90 66 86 C48 80 42 66 42 52 C42 36 50 24 64 14 Z" fill="#ffd75e" stroke="#d49a18" stroke-width="5" stroke-linejoin="round"/>'
        '<circle cx="72" cy="30" r="4" fill="#fff0a6"/><circle cx="78" cy="48" r="3" fill="#fff0a6"/>',
        '<path d="M64 16 C40 22 30 42 32 60 C34 78 48 88 64 84" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>'
        '<line x1="48" y1="48" x2="60" y2="48" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "山": (
        '<path d="M10 82 L32 38 L50 62 L68 24 L90 82 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="5" stroke-linejoin="round"/>'
        '<path d="M60 40 L68 24 L76 40 Z" fill="#ffffff" opacity="0.85"/>',
        '<path d="M22 36 L22 78 L78 78 L78 40 M50 22 L50 78" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "水": (
        '<path d="M22 24 Q34 40 22 56 Q10 72 22 86" fill="none" stroke="#6cc4ee" stroke-width="7" stroke-linecap="round"/>'
        '<path d="M50 16 Q64 38 50 56 Q36 74 50 88" fill="none" stroke="#3f93c4" stroke-width="8" stroke-linecap="round"/>'
        '<path d="M78 24 Q90 40 78 56 Q66 72 78 86" fill="none" stroke="#6cc4ee" stroke-width="7" stroke-linecap="round"/>',
        '<path d="M50 18 L50 84 M26 36 Q38 50 24 68 M74 36 Q62 50 76 68" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "火": (
        '<path d="M50 12 C68 34 80 48 76 68 C73 82 62 90 50 90 C38 90 27 82 24 68 C20 48 32 34 50 12 Z" fill="#ff7a45" stroke="#d94826" stroke-width="4"/>'
        '<path d="M50 38 C60 52 64 62 60 74 C57 82 54 85 50 85 C46 85 43 82 40 74 C36 62 40 52 50 38 Z" fill="#ffd75e"/>',
        '<path d="M50 20 C50 56 38 72 24 84 M50 56 C58 68 68 78 78 84 M28 42 L34 54 M72 42 L66 54" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "木": (
        '<line x1="50" y1="36" x2="50" y2="86" stroke="#a66b38" stroke-width="10" stroke-linecap="round"/>'
        '<circle cx="50" cy="34" r="24" fill="#7fd47a" stroke="#4ba557" stroke-width="5"/>'
        '<circle cx="32" cy="42" r="14" fill="#8fe08a"/><circle cx="68" cy="42" r="14" fill="#8fe08a"/>',
        '<path d="M50 16 L50 86 M22 40 Q50 50 78 40 M24 80 Q50 62 76 80" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "石": (
        '<path d="M18 30 L84 30 L84 42 L36 42 L24 82 L14 82 Z" fill="#c98b4e" stroke="#8f5d2c" stroke-width="4"/>'
        '<ellipse cx="58" cy="68" rx="22" ry="16" fill="#b8c0cc" stroke="#7d8794" stroke-width="5"/>',
        '<path d="M18 26 L80 26 M38 26 L22 76 M40 54 L76 54 L76 80 L40 80 Z" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"/>',
    ),
    "土": (
        '<path d="M12 82 L88 82" stroke="#8f5d2c" stroke-width="8" stroke-linecap="round"/>'
        '<path d="M24 82 Q50 32 76 82 Z" fill="#c98b4e" stroke="#8f5d2c" stroke-width="5"/>'
        '<path d="M50 22 L50 48 M50 32 Q62 22 66 32" fill="none" stroke="#4ba557" stroke-width="5" stroke-linecap="round"/>',
        '<path d="M50 18 L50 82 M28 48 L72 48 M16 82 L84 82" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "田": (
        '<rect x="16" y="18" width="68" height="64" rx="10" fill="#a8e38a" stroke="#4ba557" stroke-width="5"/>'
        '<line x1="50" y1="18" x2="50" y2="82" stroke="#4ba557" stroke-width="5"/>'
        '<line x1="16" y1="50" x2="84" y2="50" stroke="#4ba557" stroke-width="5"/>',
        '<rect x="20" y="20" width="60" height="60" rx="6" fill="none" stroke="#8f5d2c" stroke-width="7"/>'
        '<line x1="50" y1="20" x2="50" y2="80" stroke="#8f5d2c" stroke-width="6"/>'
        '<line x1="20" y1="50" x2="80" y2="50" stroke="#8f5d2c" stroke-width="6"/>',
    ),
    "人": (
        '<circle cx="50" cy="24" r="13" fill="#ffd9b3" stroke="#d98c4a" stroke-width="4"/>'
        '<path d="M50 38 L50 58 M50 58 L30 86 M50 58 L70 86 M30 48 L70 48" fill="none" stroke="#5599e8" stroke-width="8" stroke-linecap="round"/>',
        '<path d="M54 20 C48 48 36 70 22 84 M48 48 C58 64 68 76 78 84" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "口": (
        '<path d="M22 46 Q50 32 78 46 Q74 78 50 78 Q26 78 22 46 Z" fill="#ff9fb5" stroke="#d9647f" stroke-width="5"/>'
        '<path d="M36 52 Q50 48 64 52" fill="none" stroke="#ffffff" stroke-width="5" stroke-linecap="round"/>',
        '<rect x="22" y="28" width="56" height="44" rx="8" fill="none" stroke="#8f5d2c" stroke-width="7"/>',
    ),
    "目": (
        '<path d="M12 50 Q50 20 88 50 Q50 80 12 50 Z" fill="#ffffff" stroke="#4a3423" stroke-width="5"/>'
        '<circle cx="50" cy="50" r="14" fill="#5599e8"/><circle cx="50" cy="50" r="6" fill="#2c2420"/>'
        '<circle cx="55" cy="45" r="3" fill="#ffffff"/>',
        '<rect x="28" y="18" width="44" height="64" rx="6" fill="none" stroke="#8f5d2c" stroke-width="7"/>'
        '<line x1="28" y1="40" x2="72" y2="40" stroke="#8f5d2c" stroke-width="6"/>'
        '<line x1="28" y1="60" x2="72" y2="60" stroke="#8f5d2c" stroke-width="6"/>',
    ),
    "耳": (
        '<path d="M58 18 C32 18 22 42 28 62 C32 76 46 86 58 80 C68 75 68 62 56 58 C46 54 44 42 54 36 C64 30 68 18 58 18 Z" fill="#ffd9b3" stroke="#d98c4a" stroke-width="5"/>',
        '<path d="M24 22 L76 22 M34 22 L34 74 M66 22 L66 84 M34 42 L66 42 M34 58 L66 58 M22 76 L76 68" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "手": (
        '<rect x="30" y="46" width="40" height="36" rx="14" fill="#ffd9b3" stroke="#d98c4a" stroke-width="4"/>'
        '<g stroke="#d98c4a" stroke-width="7" stroke-linecap="round">'
        '<line x1="34" y1="48" x2="26" y2="26"/><line x1="44" y1="46" x2="42" y2="18"/>'
        '<line x1="56" y1="46" x2="58" y2="18"/><line x1="66" y1="48" x2="74" y2="26"/></g>',
        '<path d="M64 18 L34 26 M26 42 L74 42 M20 60 L80 60 M50 24 L50 82 Q50 88 40 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "足": (
        '<rect x="36" y="16" width="28" height="24" rx="6" fill="#ffd9b3" stroke="#d98c4a" stroke-width="4"/>'
        '<path d="M50 40 L50 66 L76 66 L76 80 L28 80 L28 66 L36 66" fill="#6cc4ee" stroke="#3f93c4" stroke-width="5" stroke-linejoin="round"/>',
        '<rect x="34" y="18" width="32" height="22" rx="4" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<path d="M50 40 L50 76 M50 56 L72 56 M34 56 L22 82 M36 64 L78 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "大": (
        '<circle cx="50" cy="22" r="11" fill="#ffd75e" stroke="#d4a017" stroke-width="4"/>'
        '<path d="M18 46 L82 46 M50 34 L50 58 L26 84 M50 58 L74 84" fill="none" stroke="#ff7a45" stroke-width="8" stroke-linecap="round"/>',
        '<path d="M18 44 L82 44 M50 18 L50 54 L22 84 M50 54 L78 84" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "小": (
        '<circle cx="50" cy="50" r="14" fill="#ff9fb5" stroke="#d9647f" stroke-width="4"/>'
        '<circle cx="24" cy="56" r="7" fill="#ffd75e"/><circle cx="76" cy="56" r="7" fill="#ffd75e"/>',
        '<path d="M50 20 L50 82 Q50 86 42 82 M30 46 L20 66 M70 46 L80 66" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "多": (
        '<circle cx="30" cy="34" r="12" fill="#ff6b6b"/><circle cx="54" cy="30" r="12" fill="#ffd75e"/>'
        '<circle cx="74" cy="40" r="12" fill="#7fd47a"/><circle cx="38" cy="64" r="12" fill="#6cc4ee"/>'
        '<circle cx="64" cy="68" r="12" fill="#b794f6"/>',
        '<path d="M36 22 L22 44 M34 26 L62 26 L36 52 M48 50 L32 76 M46 56 L76 56 L46 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "少": (
        '<circle cx="50" cy="52" r="14" fill="#6cc4ee" stroke="#3f93c4" stroke-width="4"/>',
        '<path d="M50 20 L50 62 M28 40 L20 56 M72 40 L80 56 M70 46 L26 84" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "上": (
        '<line x1="16" y1="76" x2="84" y2="76" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>'
        '<path d="M50 20 L68 42 L56 42 L56 68 L44 68 L44 42 L32 42 Z" fill="#ff9b45" stroke="#d97734" stroke-width="4" stroke-linejoin="round"/>',
        '<path d="M50 20 L50 78 M50 48 L74 48 M18 78 L82 78" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "下": (
        '<line x1="16" y1="24" x2="84" y2="24" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>'
        '<path d="M50 82 L68 60 L56 60 L56 34 L44 34 L44 60 L32 60 Z" fill="#6cc4ee" stroke="#3f93c4" stroke-width="4" stroke-linejoin="round"/>',
        '<path d="M18 24 L82 24 M50 24 L50 82 M50 48 L72 60" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "天": (
        '<rect x="10" y="14" width="80" height="44" rx="16" fill="#8fd8ff"/>'
        '<circle cx="72" cy="30" r="10" fill="#ffd75e"/>'
        '<path d="M22 44 Q32 34 42 44 Q50 38 56 46 L20 46 Z" fill="#ffffff"/>',
        '<path d="M22 24 L78 24 M18 46 L82 46 M50 24 L50 56 L22 84 M50 56 L78 84" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "地": (
        '<path d="M10 60 Q50 44 90 60 L90 86 L10 86 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="4"/>'
        '<circle cx="34" cy="70" r="5" fill="#ffd75e"/><circle cx="68" cy="72" r="5" fill="#ff9fb5"/>',
        '<path d="M16 48 L38 48 M28 24 L28 74 M16 78 L40 68 M48 48 L82 38 L80 64 M62 24 L62 66 M50 36 L50 78 Q50 84 82 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "云": (
        '<path d="M24 70 C10 70 8 48 24 46 C26 26 54 22 62 38 C76 32 92 46 84 62 C92 66 88 74 76 72 Z" fill="#ffffff" stroke="#6cc4ee" stroke-width="5" stroke-linejoin="round"/>',
        '<path d="M26 28 L74 28 M18 48 L82 48 M46 48 L26 76 L74 72 M66 60 L78 80" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    # L2 (24)
    "鸟": (
        '<ellipse cx="52" cy="54" rx="24" ry="18" fill="#6cc4ee" stroke="#3f93c4" stroke-width="4"/>'
        '<circle cx="34" cy="36" r="14" fill="#6cc4ee" stroke="#3f93c4" stroke-width="4"/>'
        '<polygon points="20,36 10,40 20,44" fill="#ffa04a"/><circle cx="30" cy="33" r="3" fill="#2c2420"/>'
        '<path d="M74 52 L90 42 L84 60 Z" fill="#3f93c4"/>',
        '<path d="M48 16 L36 28 L36 62 L76 62 L68 84 L54 80 M36 44 L66 44 M20 74 L82 74" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "鱼": (
        '<path d="M74 50 L92 32 L92 68 Z" fill="#ffa04a" stroke="#d97734" stroke-width="4"/>'
        '<ellipse cx="46" cy="50" rx="30" ry="22" fill="#ffa04a" stroke="#d97734" stroke-width="4"/>'
        '<circle cx="30" cy="44" r="4" fill="#2c2420"/>',
        '<path d="M46 18 L32 34 L68 34 M28 40 L72 40 L68 68 L32 68 Z M50 40 L50 68 M30 54 L70 54 M20 82 L80 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "虫": (
        '<circle cx="24" cy="58" r="11" fill="#7fd47a" stroke="#4ba557" stroke-width="4"/>'
        '<circle cx="44" cy="52" r="11" fill="#a8e38a" stroke="#4ba557" stroke-width="4"/>'
        '<circle cx="64" cy="56" r="11" fill="#7fd47a" stroke="#4ba557" stroke-width="4"/>'
        '<circle cx="80" cy="48" r="12" fill="#ff9fb5" stroke="#d9647f" stroke-width="4"/>'
        '<circle cx="84" cy="45" r="3" fill="#2c2420"/>',
        '<rect x="26" y="34" width="48" height="24" rx="4" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<path d="M50 18 L50 78 M24 80 L76 74 M70 66 L82 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "马": (
        '<rect x="30" y="42" width="42" height="24" rx="10" fill="#c98b4e" stroke="#8f5d2c" stroke-width="4"/>'
        '<rect x="22" y="22" width="18" height="26" rx="8" fill="#c98b4e" stroke="#8f5d2c" stroke-width="4"/>'
        '<line x1="36" y1="66" x2="36" y2="86" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>'
        '<line x1="64" y1="66" x2="64" y2="86" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
        '<path d="M26 24 L68 24 L62 50 L28 50 L28 62 L76 62 L68 84 L56 80 M20 74 L76 74" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "牛": (
        '<ellipse cx="50" cy="56" rx="24" ry="22" fill="#fff0cf" stroke="#8f5d2c" stroke-width="5"/>'
        '<path d="M30 40 Q18 22 30 16 M70 40 Q82 22 70 16" fill="none" stroke="#c98b4e" stroke-width="6" stroke-linecap="round"/>'
        '<circle cx="42" cy="50" r="3" fill="#2c2420"/><circle cx="58" cy="50" r="3" fill="#2c2420"/>'
        '<ellipse cx="50" cy="66" rx="12" ry="8" fill="#ff9fb5"/>',
        '<path d="M32 22 L24 44 M28 38 L74 38 M18 58 L82 58 M50 18 L50 86" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "羊": (
        '<circle cx="50" cy="54" r="24" fill="#ffffff" stroke="#b8c0cc" stroke-width="5"/>'
        '<path d="M30 36 C16 26 18 14 32 22 M70 36 C84 26 82 14 68 22" fill="none" stroke="#c98b4e" stroke-width="6" stroke-linecap="round"/>'
        '<circle cx="42" cy="52" r="3" fill="#2c2420"/><circle cx="58" cy="52" r="3" fill="#2c2420"/>',
        '<path d="M34 18 L42 30 M66 18 L58 30 M24 36 L76 36 M28 52 L72 52 M18 68 L82 68 M50 36 L50 86" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "花": (
        '<circle cx="50" cy="28" r="14" fill="#ff9fb5"/><circle cx="70" cy="44" r="14" fill="#ff9fb5"/>'
        '<circle cx="62" cy="66" r="14" fill="#ff9fb5"/><circle cx="38" cy="66" r="14" fill="#ff9fb5"/>'
        '<circle cx="30" cy="44" r="14" fill="#ff9fb5"/><circle cx="50" cy="48" r="12" fill="#ffd75e"/>',
        '<path d="M20 26 L80 26 M36 16 L36 34 M64 16 L64 34 M32 46 L22 76 M32 58 L32 82 M56 44 L56 80 Q56 84 80 82 M76 48 L56 64" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "草": (
        '<path d="M24 82 Q24 44 16 28 M42 82 Q44 40 50 22 M60 82 Q62 46 72 30 M76 82 Q80 54 86 42" fill="none" stroke="#4ba557" stroke-width="8" stroke-linecap="round"/>',
        '<path d="M20 24 L80 24 M36 16 L36 32 M64 16 L64 32 M30 38 L70 38 L70 58 L30 58 Z M20 72 L80 72 M50 58 L50 86" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "果": (
        '<circle cx="50" cy="54" r="26" fill="#ff6b6b" stroke="#c94444" stroke-width="5"/>'
        '<path d="M50 28 Q54 16 62 12" fill="none" stroke="#8f5d2c" stroke-width="5" stroke-linecap="round"/>'
        '<ellipse cx="64" cy="22" rx="10" ry="6" fill="#7fd47a"/>',
        '<rect x="26" y="18" width="48" height="32" rx="4" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<path d="M26 34 L74 34 M50 18 L50 86 M18 62 L82 62 M50 62 L24 84 M50 62 L76 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "雨": (
        '<path d="M22 44 C12 44 12 26 26 26 C30 14 54 12 60 24 C74 20 86 30 80 44 Z" fill="#b8d8f0" stroke="#6cc4ee" stroke-width="4"/>'
        '<g stroke="#3f93c4" stroke-width="6" stroke-linecap="round">'
        '<line x1="30" y1="54" x2="26" y2="70"/><line x1="50" y1="56" x2="46" y2="74"/><line x1="70" y1="54" x2="66" y2="70"/></g>',
        '<path d="M20 22 L80 22 M22 40 L22 80 M22 40 L78 40 L78 80 M50 22 L50 80" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>'
        '<circle cx="36" cy="54" r="4" fill="#8f5d2c"/><circle cx="36" cy="68" r="4" fill="#8f5d2c"/>'
        '<circle cx="64" cy="54" r="4" fill="#8f5d2c"/><circle cx="64" cy="68" r="4" fill="#8f5d2c"/>',
    ),
    "风": (
        '<path d="M14 36 Q48 24 72 36 Q84 42 74 50 Q66 54 62 46" fill="none" stroke="#6cc4ee" stroke-width="6" stroke-linecap="round"/>'
        '<path d="M18 58 Q54 48 80 60 Q88 66 78 74" fill="none" stroke="#8fe0a3" stroke-width="6" stroke-linecap="round"/>',
        '<path d="M26 22 C26 56 24 72 16 84 M26 22 L72 22 C70 58 74 78 86 82 M42 40 L62 72 M62 40 L40 72" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "雪": (
        '<g stroke="#6cc4ee" stroke-width="6" stroke-linecap="round">'
        '<line x1="50" y1="14" x2="50" y2="86"/><line x1="14" y1="50" x2="86" y2="50"/>'
        '<line x1="24" y1="24" x2="76" y2="76"/><line x1="76" y1="24" x2="24" y2="76"/></g>'
        '<circle cx="50" cy="50" r="10" fill="#ffffff" stroke="#6cc4ee" stroke-width="4"/>',
        '<path d="M20 20 L80 20 M24 34 L76 34 M50 20 L50 52 M28 58 L72 58 L72 82 L28 82 M32 70 L70 70" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "星": (
        '<path d="M50 10 L62 36 L90 39 L69 58 L75 86 L50 71 L25 86 L31 58 L10 39 L38 36 Z" fill="#ffd75e" stroke="#d4a017" stroke-width="5" stroke-linejoin="round"/>',
        '<rect x="30" y="16" width="40" height="26" rx="4" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<path d="M30 29 L70 29 M32 56 L72 56 M26 70 L74 70 M20 84 L80 84 M50 48 L50 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "门": (
        '<rect x="20" y="16" width="28" height="68" rx="4" fill="#c98b4e" stroke="#8f5d2c" stroke-width="4"/>'
        '<rect x="52" y="16" width="28" height="68" rx="4" fill="#c98b4e" stroke="#8f5d2c" stroke-width="4"/>'
        '<circle cx="42" cy="52" r="4" fill="#ffd75e"/><circle cx="58" cy="52" r="4" fill="#ffd75e"/>',
        '<path d="M26 24 L26 84 M44 22 L76 22 L76 84 L66 78 M32 18 L38 26" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "车": (
        '<rect x="16" y="38" width="68" height="28" rx="10" fill="#ff6b6b" stroke="#c94444" stroke-width="4"/>'
        '<path d="M28 38 L38 22 L64 22 L72 38 Z" fill="#8fd8ff" stroke="#c94444" stroke-width="4"/>'
        '<circle cx="32" cy="70" r="11" fill="#4a4a55"/><circle cx="68" cy="70" r="11" fill="#4a4a55"/>',
        '<path d="M22 26 L78 26 M40 26 L26 56 L74 56 M18 70 L82 70 M50 18 L50 86" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "船": (
        '<path d="M14 60 L86 60 L74 80 L26 80 Z" fill="#ffa04a" stroke="#d97734" stroke-width="4"/>'
        '<polygon points="48,18 48,56 76,56" fill="#ffffff" stroke="#6cc4ee" stroke-width="4"/>'
        '<line x1="48" y1="16" x2="48" y2="60" stroke="#8f5d2c" stroke-width="5"/>',
        '<path d="M20 34 L42 34 L42 82 M16 54 L46 50 M54 24 L78 24 L78 46 M54 58 L78 58 L78 80 L54 80 Z" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "家": (
        '<polygon points="50,14 14,46 86,46" fill="#ff9b45" stroke="#d97734" stroke-width="4"/>'
        '<rect x="24" y="46" width="52" height="38" rx="4" fill="#fff0cf" stroke="#c98b4e" stroke-width="4"/>'
        '<rect x="42" y="58" width="16" height="26" rx="3" fill="#c98b4e"/>',
        '<path d="M50 14 L50 22 M20 26 L80 26 M20 26 L18 36 M80 26 L82 36 M28 40 L72 40 M50 40 L30 62 M50 48 L64 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "爸": (
        '<circle cx="50" cy="34" r="18" fill="#ffd9b3" stroke="#d98c4a" stroke-width="4"/>'
        '<path d="M24 84 Q50 56 76 84 Z" fill="#5599e8"/>'
        '<circle cx="44" cy="32" r="3" fill="#2c2420"/><circle cx="56" cy="32" r="3" fill="#2c2420"/>'
        '<path d="M44 42 Q50 46 56 42" fill="none" stroke="#8f5d2c" stroke-width="3" stroke-linecap="round"/>',
        '<path d="M36 20 L22 36 M64 20 L78 36 M40 34 L62 52 M60 34 L38 52 M30 58 L70 58 L70 72 L30 72 L30 82 L76 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "妈": (
        '<circle cx="50" cy="34" r="18" fill="#ffd9b3" stroke="#d98c4a" stroke-width="4"/>'
        '<path d="M24 84 Q50 56 76 84 Z" fill="#ff9fb5"/>'
        '<circle cx="44" cy="32" r="3" fill="#2c2420"/><circle cx="56" cy="32" r="3" fill="#2c2420"/>'
        '<path d="M44 42 Q50 47 56 42" fill="none" stroke="#d9647f" stroke-width="3" stroke-linecap="round"/>',
        '<path d="M32 22 L24 58 L42 74 M42 38 L22 80 M16 48 L44 44 M52 24 L80 24 L74 56 L50 56 L50 66 L82 66 L76 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "爱": (
        '<path d="M50 82 C16 56 14 28 32 20 C42 16 48 24 50 32 C52 24 58 16 68 20 C86 28 84 56 50 82 Z" fill="#ff6b8b" stroke="#d94464" stroke-width="5"/>',
        '<path d="M24 22 L76 18 M20 40 L80 40 M24 54 L76 54 M46 42 L26 80 M42 62 L76 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "吃": (
        '<circle cx="50" cy="54" r="26" fill="#fff0cf" stroke="#d4a017" stroke-width="5"/>'
        '<circle cx="42" cy="48" r="8" fill="#ff6b6b"/><circle cx="58" cy="58" r="8" fill="#7fd47a"/>',
        '<rect x="18" y="30" width="22" height="32" rx="4" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<path d="M56 18 L48 40 M54 32 L82 32 M50 50 L74 50 L54 80 Q54 84 82 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "喝": (
        '<rect x="30" y="28" width="40" height="52" rx="8" fill="#8fd8ff" stroke="#3f93c4" stroke-width="5"/>'
        '<path d="M70 40 Q84 40 84 54 Q84 68 70 68" fill="none" stroke="#3f93c4" stroke-width="5"/>',
        '<rect x="16" y="30" width="20" height="30" rx="4" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<rect x="46" y="20" width="32" height="22" rx="4" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<path d="M46 56 L82 56 L78 82 L46 82" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "走": (
        '<circle cx="54" cy="22" r="10" fill="#ffd9b3" stroke="#d98c4a" stroke-width="4"/>'
        '<path d="M52 34 L46 58 L28 80 M46 58 L70 80 M34 46 L68 42" fill="none" stroke="#4ba557" stroke-width="7" stroke-linecap="round"/>',
        '<path d="M28 32 L72 32 M50 16 L50 48 M18 48 L82 48 M50 48 L50 76 M50 62 L72 62 M34 58 L20 84 M32 68 L80 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "飞": (
        '<path d="M16 58 Q34 26 50 44 Q66 26 84 58" fill="none" stroke="#6cc4ee" stroke-width="8" stroke-linecap="round"/>'
        '<circle cx="50" cy="48" r="10" fill="#ffd75e"/>',
        '<path d="M24 24 L64 24 C56 54 66 76 82 82 M64 42 L78 34 M66 56 L82 64" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    # L3 (16)
    "开": (
        '<rect x="14" y="22" width="22" height="58" rx="4" fill="#ffa04a" stroke="#d97734" stroke-width="4"/>'
        '<rect x="64" y="22" width="22" height="58" rx="4" fill="#ffa04a" stroke="#d97734" stroke-width="4"/>'
        '<circle cx="50" cy="50" r="12" fill="#ffd75e"/>',
        '<path d="M22 28 L78 28 M16 54 L84 54 M38 28 L34 82 M64 28 L64 84" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "关": (
        '<rect x="24" y="24" width="26" height="56" rx="4" fill="#c98b4e" stroke="#8f5d2c" stroke-width="4"/>'
        '<rect x="50" y="24" width="26" height="56" rx="4" fill="#c98b4e" stroke="#8f5d2c" stroke-width="4"/>',
        '<path d="M34 18 L42 30 M66 18 L58 30 M24 38 L76 38 M18 58 L82 58 M50 38 L50 62 L24 84 M50 62 L76 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "红": (
        '<circle cx="50" cy="50" r="32" fill="#ff6b6b" stroke="#c94444" stroke-width="6"/>',
        '<path d="M28 22 L18 46 L34 46 L20 68 L38 64 M48 34 L80 34 M64 34 L64 74 M44 74 L84 74" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "黄": (
        '<circle cx="50" cy="50" r="32" fill="#ffd75e" stroke="#d4a017" stroke-width="6"/>',
        '<path d="M20 26 L80 26 M36 16 L36 36 M64 16 L64 36 M24 44 L76 44 L76 68 L24 68 Z M50 44 L50 68 M34 74 L22 86 M66 74 L78 86" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "蓝": (
        '<circle cx="50" cy="50" r="32" fill="#6cc4ee" stroke="#3f93c4" stroke-width="6"/>',
        '<path d="M20 22 L80 22 M36 14 L36 30 M64 14 L64 30 M26 38 L26 56 M40 36 L40 58 M54 44 L78 44 M24 64 L76 64 L76 82 L24 82 Z" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "绿": (
        '<circle cx="50" cy="50" r="32" fill="#7fd47a" stroke="#4ba557" stroke-width="6"/>',
        '<path d="M28 22 L18 46 L34 46 L20 68 L38 64 M48 24 L76 24 L72 44 M46 46 L82 46 M64 46 L64 84 M50 60 L44 74 M76 60 L82 74" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "高": (
        '<rect x="34" y="16" width="32" height="68" rx="6" fill="#6cc4ee" stroke="#3f93c4" stroke-width="5"/>'
        '<polygon points="50,6 28,22 72,22" fill="#ff9b45"/>',
        '<path d="M50 14 L50 22 M20 24 L80 24 M34 32 L66 32 L66 46 L34 46 Z M22 56 L78 56 L78 84 M22 56 L22 84 M38 64 L62 64 L62 76 L38 76 Z" fill="none" stroke="#8f5d2c" stroke-width="5" stroke-linecap="round"/>',
    ),
    "矮": (
        '<rect x="26" y="54" width="48" height="30" rx="8" fill="#8fe0a3" stroke="#4ba557" stroke-width="5"/>',
        '<path d="M22 36 L42 36 M32 22 L32 76 M52 24 L80 20 M66 22 L66 50 M50 62 L82 62 M60 54 L54 82 M74 58 L64 82" fill="none" stroke="#8f5d2c" stroke-width="5" stroke-linecap="round"/>',
    ),
    "长": (
        '<rect x="10" y="42" width="80" height="18" rx="9" fill="#ffa04a" stroke="#d97734" stroke-width="5"/>',
        '<path d="M68 20 L34 38 M20 50 L82 50 M38 22 L38 80 L58 70 M46 50 L78 82" fill="none" stroke="#8f5d2c" stroke-width="7" stroke-linecap="round"/>',
    ),
    "短": (
        '<rect x="34" y="42" width="32" height="18" rx="9" fill="#b794f6" stroke="#7f5ccc" stroke-width="5"/>',
        '<path d="M20 38 L42 38 M32 22 L32 78 M50 24 L82 24 M52 38 L78 38 L78 56 L52 56 Z M48 80 L84 80" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "快": (
        '<path d="M16 54 L66 54 M52 36 L74 54 L52 72" fill="none" stroke="#ff6b6b" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="14" y1="36" x2="36" y2="36" stroke="#ffd75e" stroke-width="6" stroke-linecap="round"/>'
        '<line x1="14" y1="72" x2="36" y2="72" stroke="#ffd75e" stroke-width="6" stroke-linecap="round"/>',
        '<path d="M26 20 L26 84 M16 42 L14 56 M34 38 L38 48 M44 36 L78 36 L74 56 M40 56 L84 56 M60 20 L60 56 L42 84 M60 56 L82 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "慢": (
        '<circle cx="48" cy="56" r="22" fill="#ffa04a" stroke="#d97734" stroke-width="5"/>'
        '<path d="M24 76 L76 76 Q84 76 84 68" fill="none" stroke="#7fd47a" stroke-width="8" stroke-linecap="round"/>',
        '<path d="M24 20 L24 84 M42 20 L78 20 L78 38 L42 38 Z M42 46 L80 46 L80 58 L42 58 Z M46 66 L76 66 L50 84 M50 68 L78 84" fill="none" stroke="#8f5d2c" stroke-width="5" stroke-linecap="round"/>',
    ),
    "笑": (
        '<circle cx="50" cy="50" r="34" fill="#ffd75e" stroke="#d4a017" stroke-width="5"/>'
        '<path d="M32 42 Q38 34 44 42 M56 42 Q62 34 68 42" fill="none" stroke="#4a3423" stroke-width="5" stroke-linecap="round"/>'
        '<path d="M32 58 Q50 76 68 58" fill="none" stroke="#d94444" stroke-width="6" stroke-linecap="round"/>',
        '<path d="M24 26 L44 26 M56 26 L78 26 M24 54 L76 54 M50 40 L50 62 L24 84 M50 62 L76 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "哭": (
        '<circle cx="50" cy="50" r="34" fill="#c9e9ff" stroke="#6cc4ee" stroke-width="5"/>'
        '<circle cx="38" cy="42" r="4" fill="#4a3423"/><circle cx="62" cy="42" r="4" fill="#4a3423"/>'
        '<path d="M36 66 Q50 56 64 66" fill="none" stroke="#4a3423" stroke-width="5" stroke-linecap="round"/>'
        '<path d="M38 50 L36 60 M62 50 L64 60" stroke="#3f93c4" stroke-width="4" stroke-linecap="round"/>',
        '<rect x="20" y="20" width="22" height="18" rx="3" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<rect x="58" y="20" width="22" height="18" rx="3" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<path d="M20 56 L80 56 M50 42 L50 64 L24 84 M50 64 L76 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
    "看": (
        '<path d="M20 26 Q50 14 80 26" fill="none" stroke="#d98c4a" stroke-width="8" stroke-linecap="round"/>'
        '<path d="M22 58 Q50 38 78 58 Q50 78 22 58 Z" fill="#ffffff" stroke="#4a3423" stroke-width="4"/>'
        '<circle cx="50" cy="58" r="9" fill="#5599e8"/>',
        '<path d="M68 18 L28 24 M22 36 L78 36 M18 48 L82 48 M48 22 L32 60 M36 56 L68 56 L68 84 L36 84 Z M36 70 L68 70" fill="none" stroke="#8f5d2c" stroke-width="5" stroke-linecap="round"/>',
    ),
    "听": (
        '<path d="M34 32 C22 32 18 46 22 58 C26 68 36 70 40 62" fill="none" stroke="#d98c4a" stroke-width="7" stroke-linecap="round"/>'
        '<path d="M54 38 Q66 50 54 62 M66 28 Q84 50 66 72" fill="none" stroke="#6cc4ee" stroke-width="6" stroke-linecap="round"/>',
        '<rect x="18" y="28" width="22" height="32" rx="4" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
        '<path d="M78 20 L52 30 L52 78 M52 46 L84 46 M68 46 L68 84" fill="none" stroke="#8f5d2c" stroke-width="6" stroke-linecap="round"/>',
    ),
}


def hanzi_evolution_svgs(glyph: str, color: str = "#ffd75e") -> tuple[str, str]:
    """返回单个汉字的（象形插画 SVG, 古体简化线稿 SVG），用于 flash_card.evolution。"""
    if glyph in _HANZI_PICTO:
        pic, line = _HANZI_PICTO[glyph]
    else:
        safe = escape(glyph[:2])
        pic = (
            f'<circle cx="50" cy="50" r="34" fill="{escape(color)}" stroke="#d98c4a" stroke-width="5"/>'
            f'<text x="50" y="64" text-anchor="middle" font-size="40" fill="#4a3423">{safe}</text>'
        )
        line = (
            '<rect x="20" y="20" width="60" height="60" rx="14" fill="none" stroke="#8f5d2c" stroke-width="6"/>'
            f'<text x="50" y="64" text-anchor="middle" font-size="38" fill="#8f5d2c">{safe}</text>'
        )
    return (
        f'<svg viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg">{pic}</svg>',
        f'<svg viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg">{line}</svg>',
    )


def _scene_illustration(kind: str) -> str:
    """为 12 周科普/习惯主题生成可识别的绘本风中央图形。"""
    scenes: dict[str, str] = {
        "brush_teeth": (
            '<rect x="250" y="135" width="300" height="190" rx="46" fill="#fffaf0" stroke="#e2b97e" stroke-width="6"/>'
            '<rect x="295" y="185" width="46" height="58" rx="14" fill="#ffffff" stroke="#d5e8f6" stroke-width="5"/>'
            '<rect x="350" y="185" width="46" height="58" rx="14" fill="#ffffff" stroke="#d5e8f6" stroke-width="5"/>'
            '<rect x="405" y="185" width="46" height="58" rx="14" fill="#ffffff" stroke="#d5e8f6" stroke-width="5"/>'
            '<rect x="460" y="185" width="46" height="58" rx="14" fill="#ffffff" stroke="#d5e8f6" stroke-width="5"/>'
            '<rect x="280" y="268" width="240" height="22" rx="11" fill="#6cc4ee" stroke="#3f93c4" stroke-width="4"/>'
            '<rect x="468" y="246" width="54" height="24" rx="6" fill="#fff3b0" stroke="#e0a835" stroke-width="4"/>'
            '<circle cx="318" cy="172" r="10" fill="#a8e6ff" opacity="0.9"/><circle cx="496" cy="166" r="12" fill="#a8e6ff" opacity="0.9"/>'
        ),
        "tidy_toys": (
            '<rect x="235" y="190" width="330" height="145" rx="28" fill="#ffd75e" stroke="#d49a18" stroke-width="6"/>'
            '<rect x="220" y="168" width="360" height="34" rx="16" fill="#ff9b45" stroke="#d97734" stroke-width="5"/>'
            '<circle cx="315" cy="148" r="24" fill="#ff6b6b" stroke="#c94444" stroke-width="4"/>'
            '<rect x="372" y="122" width="48" height="48" rx="10" fill="#6cc4ee" stroke="#3f93c4" stroke-width="4"/>'
            '<polygon points="480,120 512,170 448,170" fill="#7fd47a" stroke="#4ba557" stroke-width="4"/>'
        ),
        "day_night": (
            '<circle cx="400" cy="235" r="112" fill="#6cc4ee" stroke="#3f93c4" stroke-width="6"/>'
            '<path d="M400 123 A112 112 0 0 1 400 347 Z" fill="#2d4468"/>'
            '<circle cx="220" cy="180" r="44" fill="#ffd75e" stroke="#e09020" stroke-width="5"/>'
            '<path d="M610 148 C582 152 570 174 574 196 C578 216 598 228 618 222 C598 214 592 198 594 182 C596 168 602 156 610 148 Z" fill="#fff0a6" stroke="#d4a017" stroke-width="4"/>'
            '<circle cx="570" cy="138" r="6" fill="#ffd75e"/><circle cx="640" cy="196" r="5" fill="#ffd75e"/>'
        ),
        "traffic_light": (
            '<rect x="342" y="110" width="116" height="236" rx="30" fill="#4a4a55" stroke="#2c2c34" stroke-width="6"/>'
            '<circle cx="400" cy="162" r="26" fill="#ff6b6b" stroke="#c94444" stroke-width="4"/>'
            '<circle cx="400" cy="228" r="26" fill="#ffd75e" stroke="#d4a017" stroke-width="4"/>'
            '<circle cx="400" cy="294" r="26" fill="#7fd47a" stroke="#4ba557" stroke-width="4"/>'
            '<rect x="388" y="346" width="24" height="44" fill="#7d8794"/>'
        ),
        "rainbow": (
            '<path d="M204 318 A196 196 0 0 1 596 318" fill="none" stroke="#ff6b6b" stroke-width="15"/>'
            '<path d="M219 318 A181 181 0 0 1 581 318" fill="none" stroke="#ffa04a" stroke-width="15"/>'
            '<path d="M234 318 A166 166 0 0 1 566 318" fill="none" stroke="#ffd75e" stroke-width="15"/>'
            '<path d="M249 318 A151 151 0 0 1 551 318" fill="none" stroke="#7fd47a" stroke-width="15"/>'
            '<path d="M264 318 A136 136 0 0 1 536 318" fill="none" stroke="#6cc4ee" stroke-width="15"/>'
            '<path d="M279 318 A121 121 0 0 1 521 318" fill="none" stroke="#7b93f7" stroke-width="15"/>'
            '<path d="M294 318 A106 106 0 0 1 506 318" fill="none" stroke="#b794f6" stroke-width="15"/>'
            '<circle cx="212" cy="322" r="34" fill="#ffffff"/><circle cx="588" cy="322" r="34" fill="#ffffff"/>'
        ),
        "deep_breath": (
            '<circle cx="400" cy="225" r="95" fill="#d9f4ff" stroke="#6cc4ee" stroke-width="6"/>'
            '<circle cx="400" cy="225" r="64" fill="#fff8d6" stroke="#ffd75e" stroke-width="5"/>'
            '<path d="M366 218 Q380 204 394 218 M406 218 Q420 204 434 218" fill="none" stroke="#4a3423" stroke-width="5" stroke-linecap="round"/>'
            '<path d="M376 244 Q400 264 424 244" fill="none" stroke="#ef7f3a" stroke-width="5" stroke-linecap="round"/>'
            '<path d="M220 225 Q260 190 290 225 M510 225 Q540 190 580 225" fill="none" stroke="#6cc4ee" stroke-width="6" stroke-linecap="round"/>'
        ),
        "ant_trail": (
            '<path d="M140 300 Q280 220 400 265 T660 210" fill="none" stroke="#e2b97e" stroke-width="18" stroke-dasharray="18 14" stroke-linecap="round"/>'
            '<g fill="#6b4428"><circle cx="240" cy="260" r="14"/><circle cx="264" cy="256" r="11"/><circle cx="284" cy="252" r="10"/>'
            '<circle cx="420" cy="264" r="14"/><circle cx="444" cy="258" r="11"/><circle cx="464" cy="252" r="10"/>'
            '<circle cx="580" cy="228" r="14"/><circle cx="604" cy="222" r="11"/><circle cx="624" cy="216" r="10"/></g>'
        ),
        "sharing": (
            '<polygon points="400,265 360,335 440,335" fill="#ff9b45" stroke="#d97734" stroke-width="5"/>'
            '<line x1="210" y1="258" x2="590" y2="258" stroke="#8f5d2c" stroke-width="14" stroke-linecap="round"/>'
            '<circle cx="260" cy="216" r="30" fill="#ff9fb5" stroke="#d9647f" stroke-width="5"/>'
            '<circle cx="540" cy="216" r="30" fill="#6cc4ee" stroke="#3f93c4" stroke-width="5"/>'
            '<path d="M400 185 C375 166 375 144 390 138 C397 135 400 142 400 146 C400 142 403 135 410 138 C425 144 425 166 400 185 Z" fill="#ff6b8b"/>'
        ),
        "butterfly": (
            '<circle cx="195" cy="240" r="24" fill="#fff0cf" stroke="#d4a017" stroke-width="5"/>'
            '<g><circle cx="310" cy="244" r="14" fill="#7fd47a"/><circle cx="332" cy="240" r="14" fill="#8fe08a"/><circle cx="354" cy="244" r="14" fill="#7fd47a"/></g>'
            '<ellipse cx="455" cy="240" rx="22" ry="34" fill="#d9b484" stroke="#8f5d2c" stroke-width="5"/>'
            '<ellipse cx="575" cy="224" rx="28" ry="22" fill="#ff9fb5" stroke="#d9647f" stroke-width="4"/>'
            '<ellipse cx="625" cy="224" rx="28" ry="22" fill="#ffd75e" stroke="#d4a017" stroke-width="4"/>'
            '<rect x="594" y="206" width="12" height="58" rx="6" fill="#6b4428"/>'
        ),
        "dinosaur": (
            '<ellipse cx="405" cy="255" rx="95" ry="56" fill="#7fd47a" stroke="#4ba557" stroke-width="6"/>'
            '<circle cx="305" cy="196" r="36" fill="#7fd47a" stroke="#4ba557" stroke-width="6"/>'
            '<circle cx="294" cy="188" r="6" fill="#2c2420"/>'
            '<path d="M495 256 L565 232 L512 282 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="5"/>'
            '<rect x="348" y="298" width="26" height="44" rx="10" fill="#4ba557"/>'
            '<rect x="438" y="298" width="26" height="44" rx="10" fill="#4ba557"/>'
            '<circle cx="590" cy="148" r="24" fill="#ffa04a" stroke="#d97734" stroke-width="5"/>'
        ),
        "digestion": (
            '<rect x="275" y="136" width="250" height="206" rx="46" fill="#fffaf0" stroke="#e2b97e" stroke-width="6"/>'
            '<circle cx="400" cy="176" r="20" fill="#ff6b6b" stroke="#c94444" stroke-width="4"/>'
            '<path d="M400 198 L400 232 Q400 264 432 264 Q456 264 456 286 Q456 312 368 312" fill="none" stroke="#ff9b45" stroke-width="18" stroke-linecap="round"/>'
        ),
        "rocket_eco": (
            '<path d="M310 120 C346 156 356 210 356 270 L264 270 C264 210 274 156 310 120 Z" fill="#ffffff" stroke="#3f93c4" stroke-width="6"/>'
            '<circle cx="310" cy="204" r="22" fill="#8fd8ff" stroke="#3f93c4" stroke-width="5"/>'
            '<polygon points="264,250 236,294 264,284" fill="#ff6b6b"/><polygon points="356,250 384,294 356,284" fill="#ff6b6b"/>'
            '<polygon points="288,274 310,330 332,274" fill="#ffd75e"/>'
            '<rect x="465" y="205" width="76" height="96" rx="12" fill="#7fd47a" stroke="#4ba557" stroke-width="5"/>'
            '<rect x="556" y="205" width="76" height="96" rx="12" fill="#6cc4ee" stroke="#3f93c4" stroke-width="5"/>'
        ),
    }
    return scenes.get(kind, scenes["rainbow"])


def build_science_poster_svg(
    title: str,
    subtitle: str,
    scene_kind: str,
    highlights: list[str],
    week: int,
    stage: str,
) -> str:
    """生成 800×500 绘本风科普/习惯图解 SVG（纯矢量、零脚本、零外链，上下留出舞台安全区防遮挡）。"""
    safe_title = escape(title[:28])
    safe_sub = escape(subtitle[:42])
    safe_badge = escape(f"{stage} · 第 {week} 周科普图卡")
    pills = []
    xs = [168, 400, 632]
    for i, item in enumerate(highlights[:3]):
        cx = xs[i]
        pills.append(
            f'<rect x="{cx - 98}" y="346" width="196" height="44" rx="22" fill="#fffdf6" stroke="#e5bd80" stroke-width="4"/>'
            f'<text x="{cx}" y="375" text-anchor="middle" font-size="18" fill="#5e3d21" font-family="sans-serif">{escape(item[:11])}</text>'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">'
        '<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#dff4ff"/><stop offset="58%" stop-color="#fff8e1"/><stop offset="100%" stop-color="#e5f8d6"/>'
        '</linearGradient></defs>'
        '<rect width="800" height="500" fill="url(#sky)"/>'
        '<path d="M0 370 Q200 330 400 365 T800 355 L800 500 L0 500 Z" fill="#b4e89a" opacity="0.78"/>'
        '<rect x="284" y="44" width="232" height="36" rx="18" fill="#ff9b45"/>'
        f'<text x="400" y="68" text-anchor="middle" font-size="18" fill="#ffffff" font-family="sans-serif">{safe_badge}</text>'
        f'<text x="400" y="114" text-anchor="middle" font-size="30" font-weight="bold" fill="#543820" font-family="sans-serif">{safe_title}</text>'
        f'<g transform="translate(80, 44) scale(0.8)">{_scene_illustration(scene_kind)}</g>'
        f'<text x="400" y="330" text-anchor="middle" font-size="20" fill="#6b4b2a" font-family="sans-serif">{safe_sub}</text>'
        f'{"".join(pills)}'
        '</svg>\n'
    )


def build_hanzi_chart_svg(week: int, stage: str, hanzi_items: list[dict[str, str]]) -> str:
    """生成每周象形汉字总览图卡 SVG（最多 6 字，留出上下舞台安全区防遮挡）。"""
    safe_head = escape(f"{stage} 第 {week} 周 · 象形汉字小图卡")
    cards = []
    cols = 3
    for idx, item in enumerate(hanzi_items[:6]):
        row, col = divmod(idx, cols)
        x = 84 + col * 222
        y = 104 + row * 156
        glyph = escape(str(item.get("glyph", ""))[:2])
        pinyin = escape(str(item.get("pinyin", ""))[:12])
        meaning = escape(str(item.get("meaning", ""))[:10])
        cards.append(
            f'<rect x="{x}" y="{y}" width="188" height="140" rx="22" fill="#fffdf6" stroke="#e4bc7b" stroke-width="4"/>'
            f'<text x="{x + 94}" y="{y + 28}" text-anchor="middle" font-size="16" fill="#9a6c3b" font-family="sans-serif">{pinyin}</text>'
            f'<text x="{x + 94}" y="{y + 92}" text-anchor="middle" font-size="56" font-weight="bold" fill="#ef7f3a" font-family="serif">{glyph}</text>'
            f'<text x="{x + 94}" y="{y + 124}" text-anchor="middle" font-size="16" fill="#5c3e24" font-family="sans-serif">{meaning}</text>'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">'
        '<rect width="800" height="500" fill="#fff7e2"/>'
        '<rect x="220" y="42" width="360" height="44" rx="22" fill="#ff9b45"/>'
        f'<text x="400" y="71" text-anchor="middle" font-size="20" fill="#ffffff" font-family="sans-serif">{safe_head}</text>'
        f'{"".join(cards)}'
        '</svg>\n'
    )
