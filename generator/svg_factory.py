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
    """为 12 周科普/习惯主题生成绘本级分步图解中央图形（纯白名单几何/文字，零脚本零外链）。"""
    scenes: dict[str, str] = {
        "brush_teeth": (
            # 微笑牙齿小剧场 + 巴氏画圈箭头 + 泡泡闪星
            '<rect x="170" y="96" width="460" height="236" rx="46" fill="#fffaf0" stroke="#e4bc7b" stroke-width="6"/>'
            '<rect x="206" y="126" width="388" height="104" rx="34" fill="#ffe2e8" stroke="#f2a2b4" stroke-width="4"/>'
            '<g fill="#ffffff" stroke="#b9dcf2" stroke-width="4">'
            '<rect x="234" y="142" width="54" height="66" rx="16"/><rect x="298" y="142" width="54" height="66" rx="16"/>'
            '<rect x="362" y="142" width="54" height="66" rx="16"/><rect x="426" y="142" width="54" height="66" rx="16"/>'
            '<rect x="490" y="142" width="54" height="66" rx="16"/></g>'
            '<path d="M262 174 A22 22 0 1 1 284 192" fill="none" stroke="#3f93c4" stroke-width="5" stroke-dasharray="6 4" stroke-linecap="round"/>'
            '<polygon points="288,186 286,200 274,194" fill="#3f93c4"/>'
            '<path d="M402 174 A22 22 0 1 1 424 192" fill="none" stroke="#3f93c4" stroke-width="5" stroke-dasharray="6 4" stroke-linecap="round"/>'
            '<polygon points="428,186 426,200 414,194" fill="#3f93c4"/>'
            '<rect x="232" y="256" width="290" height="26" rx="13" fill="#59bce8" stroke="#2f7ca8" stroke-width="4"/>'
            '<rect x="456" y="226" width="70" height="32" rx="8" fill="#fff2a6" stroke="#d99d24" stroke-width="4"/>'
            '<g stroke="#d99d24" stroke-width="3"><line x1="470" y1="228" x2="470" y2="256"/><line x1="486" y1="228" x2="486" y2="256"/><line x1="502" y1="228" x2="502" y2="256"/><line x1="516" y1="228" x2="516" y2="256"/></g>'
            '<circle cx="246" cy="128" r="14" fill="#dff6ff" stroke="#7fd1f2" stroke-width="3"/>'
            '<circle cx="540" cy="124" r="16" fill="#dff6ff" stroke="#7fd1f2" stroke-width="3"/>'
            '<circle cx="566" cy="148" r="9" fill="#ffffff" stroke="#7fd1f2" stroke-width="2.5"/>'
            '<path d="M350 296 Q388 312 426 296" fill="none" stroke="#e97b25" stroke-width="5" stroke-linecap="round"/>'
        ),
        "tidy_toys": (
            # 三色分类收纳箱 + 玩具飞入弧线
            '<rect x="130" y="204" width="166" height="122" rx="22" fill="#ffd966" stroke="#c98e1b" stroke-width="5"/>'
            '<rect x="120" y="184" width="186" height="28" rx="14" fill="#ff9f43" stroke="#c96b18" stroke-width="4"/>'
            '<rect x="318" y="204" width="166" height="122" rx="22" fill="#9bdcff" stroke="#3c87b5" stroke-width="5"/>'
            '<rect x="308" y="184" width="186" height="28" rx="14" fill="#52b4ea" stroke="#2c759e" stroke-width="4"/>'
            '<rect x="506" y="204" width="166" height="122" rx="22" fill="#a6e8a4" stroke="#44994d" stroke-width="5"/>'
            '<rect x="496" y="184" width="186" height="28" rx="14" fill="#63cb6d" stroke="#36843f" stroke-width="4"/>'
            '<circle cx="212" cy="130" r="24" fill="#ff6b6b" stroke="#c73c3c" stroke-width="4"/>'
            '<rect x="378" y="108" width="46" height="46" rx="10" fill="#6cc4ee" stroke="#347da8" stroke-width="4"/>'
            '<polygon points="588,104 618,154 558,154" fill="#7fd47a" stroke="#429648" stroke-width="4"/>'
            '<path d="M212 158 L212 180 M401 158 L401 180 M588 158 L588 180" stroke="#8a5a2b" stroke-width="5" stroke-dasharray="5 4" stroke-linecap="round"/>'
            '<text x="213" y="274" text-anchor="middle" font-size="22" font-weight="bold" fill="#7a4a12" font-family="sans-serif">球类家</text>'
            '<text x="401" y="274" text-anchor="middle" font-size="22" font-weight="bold" fill="#1f5a7d" font-family="sans-serif">积木家</text>'
            '<text x="589" y="274" text-anchor="middle" font-size="22" font-weight="bold" fill="#23612b" font-family="sans-serif">绘本家</text>'
        ),
        "day_night": (
            # 太阳照射 + 地球自转轴与旋转箭头 + 昼夜半球 + 弯月星空
            '<rect x="400" y="96" width="290" height="240" rx="34" fill="#273c68" opacity="0.92"/>'
            '<rect x="110" y="96" width="290" height="240" rx="34" fill="#dff5ff" opacity="0.9"/>'
            '<circle cx="204" cy="178" r="46" fill="#ffd75e" stroke="#e09020" stroke-width="5"/>'
            '<g stroke="#ffa834" stroke-width="5" stroke-linecap="round">'
            '<line x1="262" y1="178" x2="296" y2="178"/><line x1="252" y1="146" x2="282" y2="132"/><line x1="252" y1="210" x2="282" y2="224"/></g>'
            '<circle cx="400" cy="216" r="96" fill="#67c2ef" stroke="#2f7ca8" stroke-width="6"/>'
            '<path d="M350 164 Q380 156 392 188 Q364 214 334 198 Z" fill="#7fd47a"/>'
            '<path d="M400 120 A96 96 0 0 1 400 312 Z" fill="#1e3157" opacity="0.88"/>'
            '<line x1="400" y1="98" x2="400" y2="334" stroke="#ffd75e" stroke-width="4" stroke-dasharray="7 5"/>'
            '<path d="M356 284 Q400 308 444 284" fill="none" stroke="#ff9b45" stroke-width="6" stroke-linecap="round"/>'
            '<polygon points="448,280 434,276 440,292" fill="#ff9b45"/>'
            '<path d="M618 140 C588 144 574 166 578 190 C582 212 602 226 624 218 C602 210 596 194 598 176 C600 162 608 148 618 140 Z" fill="#fff0a6" stroke="#d4a017" stroke-width="4"/>'
            '<circle cx="546" cy="144" r="6" fill="#ffd75e"/><circle cx="644" cy="214" r="5" fill="#ffd75e"/><circle cx="556" cy="264" r="4" fill="#fff4b8"/>'
            '<text x="204" y="294" text-anchor="middle" font-size="22" font-weight="bold" fill="#8f5416" font-family="sans-serif">面向太阳 · 白天</text>'
            '<text x="588" y="294" text-anchor="middle" font-size="22" font-weight="bold" fill="#ffe89c" font-family="sans-serif">背向太阳 · 黑夜</text>'
        ),
        "traffic_light": (
            # 斑马线马路 + 立体红绿灯 + 三条醒目安全口诀标牌
            '<rect x="112" y="268" width="576" height="66" rx="18" fill="#5e6573"/>'
            '<g fill="#ffffff"><rect x="148" y="290" width="52" height="22" rx="6"/><rect x="228" y="290" width="52" height="22" rx="6"/><rect x="520" y="290" width="52" height="22" rx="6"/><rect x="600" y="290" width="52" height="22" rx="6"/></g>'
            '<rect x="348" y="96" width="104" height="206" rx="28" fill="#3a3d47" stroke="#1f2128" stroke-width="6"/>'
            '<circle cx="400" cy="142" r="24" fill="#ff5f5f" stroke="#c93636" stroke-width="4"/>'
            '<circle cx="400" cy="200" r="24" fill="#ffd447" stroke="#cf9612" stroke-width="4"/>'
            '<circle cx="400" cy="258" r="24" fill="#63d471" stroke="#369444" stroke-width="4"/>'
            '<rect x="390" y="302" width="20" height="32" fill="#7d8794"/>'
            '<rect x="128" y="118" width="184" height="44" rx="22" fill="#ffe4e4" stroke="#ff7070" stroke-width="4"/>'
            '<text x="220" y="147" text-anchor="middle" font-size="20" font-weight="bold" fill="#b82c2c" font-family="sans-serif">红灯停 · 站稳</text>'
            '<rect x="488" y="176" width="184" height="44" rx="22" fill="#fff4d1" stroke="#e0a928" stroke-width="4"/>'
            '<text x="580" y="205" text-anchor="middle" font-size="20" font-weight="bold" fill="#9c6b0a" font-family="sans-serif">黄灯等一等</text>'
            '<rect x="488" y="232" width="184" height="44" rx="22" fill="#def9e1" stroke="#54b862" stroke-width="4"/>'
            '<text x="580" y="261" text-anchor="middle" font-size="20" font-weight="bold" fill="#216e2d" font-family="sans-serif">绿灯牵手走</text>'
        ),
        "rainbow": (
            # 雨滴+阳光折射成七色彩虹桥 + 云朵
            '<circle cx="176" cy="144" r="36" fill="#ffd75e" stroke="#e09020" stroke-width="5"/>'
            '<path d="M222 152 L286 184" stroke="#ffb83a" stroke-width="5" stroke-dasharray="8 6" stroke-linecap="round"/>'
            '<path d="M204 316 A196 196 0 0 1 596 316" fill="none" stroke="#ff6b6b" stroke-width="15"/>'
            '<path d="M219 316 A181 181 0 0 1 581 316" fill="none" stroke="#ffa04a" stroke-width="15"/>'
            '<path d="M234 316 A166 166 0 0 1 566 316" fill="none" stroke="#ffd75e" stroke-width="15"/>'
            '<path d="M249 316 A151 151 0 0 1 551 316" fill="none" stroke="#7fd47a" stroke-width="15"/>'
            '<path d="M264 316 A136 136 0 0 1 536 316" fill="none" stroke="#6cc4ee" stroke-width="15"/>'
            '<path d="M279 316 A121 121 0 0 1 521 316" fill="none" stroke="#7b93f7" stroke-width="15"/>'
            '<path d="M294 316 A106 106 0 0 1 506 316" fill="none" stroke="#b794f6" stroke-width="15"/>'
            '<g fill="#ffffff" stroke="#b5e0f7" stroke-width="4">'
            '<circle cx="196" cy="316" r="34"/><circle cx="232" cy="310" r="28"/>'
            '<circle cx="568" cy="310" r="28"/><circle cx="604" cy="316" r="34"/></g>'
            '<g fill="#6cc4ee"><ellipse cx="626" cy="144" rx="8" ry="14"/><ellipse cx="654" cy="166" rx="7" ry="12"/><ellipse cx="606" cy="176" rx="7" ry="12"/></g>'
        ),
        "deep_breath": (
            # 3步闻花香吹蜡烛深呼吸图解
            '<rect x="116" y="128" width="166" height="178" rx="28" fill="#fffdf6" stroke="#7fd47a" stroke-width="5"/>'
            '<circle cx="199" cy="192" r="28" fill="#ff9fb5"/><circle cx="199" cy="192" r="12" fill="#ffd75e"/>'
            '<line x1="199" y1="220" x2="199" y2="262" stroke="#4ba557" stroke-width="6" stroke-linecap="round"/>'
            '<text x="199" y="290" text-anchor="middle" font-size="19" font-weight="bold" fill="#2f6e37" font-family="sans-serif">1. 闻闻花香</text>'
            '<rect x="317" y="114" width="166" height="196" rx="28" fill="#dff5ff" stroke="#5cb8e6" stroke-width="5"/>'
            '<circle cx="400" cy="198" r="46" fill="#fff8d6" stroke="#f0b63a" stroke-width="5"/>'
            '<path d="M378 192 Q388 182 398 192 M404 192 Q414 182 424 192" fill="none" stroke="#4a3423" stroke-width="4" stroke-linecap="round"/>'
            '<path d="M384 214 Q400 228 416 214" fill="none" stroke="#ef7f3a" stroke-width="4" stroke-linecap="round"/>'
            '<text x="400" y="290" text-anchor="middle" font-size="19" font-weight="bold" fill="#206385" font-family="sans-serif">2. 停 2 秒</text>'
            '<rect x="518" y="128" width="166" height="178" rx="28" fill="#fff5e6" stroke="#ff9b45" stroke-width="5"/>'
            '<rect x="588" y="196" width="24" height="62" rx="6" fill="#ff9fb5" stroke="#d9647f" stroke-width="4"/>'
            '<path d="M600 158 C612 174 612 188 600 194 C588 188 588 174 600 158 Z" fill="#ffd75e" stroke="#ef7f3a" stroke-width="3"/>'
            '<path d="M542 182 Q564 174 580 182" fill="none" stroke="#6cc4ee" stroke-width="5" stroke-linecap="round"/>'
            '<text x="601" y="290" text-anchor="middle" font-size="19" font-weight="bold" fill="#9a5018" font-family="sans-serif">3. 慢慢吹气</text>'
        ),
        "ant_trail": (
            # 气味虚线小路 + 蚂蚁队列 + 食物饼干 + 蚁巢
            '<circle cx="152" cy="286" r="44" fill="#d9a86c" stroke="#9a642c" stroke-width="5"/>'
            '<text x="152" y="294" text-anchor="middle" font-size="20" font-weight="bold" fill="#fffdf6" font-family="sans-serif">蚁巢</text>'
            '<path d="M196 274 Q320 196 420 250 T626 196" fill="none" stroke="#e2a84b" stroke-width="16" stroke-dasharray="16 12" stroke-linecap="round"/>'
            '<g fill="#5c3920">'
            '<circle cx="272" cy="242" r="13"/><circle cx="294" cy="236" r="10"/><circle cx="312" cy="232" r="9"/>'
            '<circle cx="422" cy="252" r="13"/><circle cx="444" cy="246" r="10"/><circle cx="462" cy="242" r="9"/>'
            '<circle cx="548" cy="222" r="13"/><circle cx="570" cy="216" r="10"/><circle cx="588" cy="212" r="9"/></g>'
            '<circle cx="654" cy="184" r="34" fill="#ffd75e" stroke="#d4931c" stroke-width="5"/>'
            '<circle cx="644" cy="176" r="4" fill="#8f5d2c"/><circle cx="662" cy="182" r="4" fill="#8f5d2c"/><circle cx="650" cy="196" r="4" fill="#8f5d2c"/>'
            '<text x="410" y="160" text-anchor="middle" font-size="21" font-weight="bold" fill="#8a5422" font-family="sans-serif">触角闻气味 · 排成一队搬食物</text>'
        ),
        "sharing": (
            # 快乐跷跷板 + 两个笑脸小伙伴 + 爱心气泡
            '<polygon points="400,262 356,332 444,332" fill="#ff9b45" stroke="#d97734" stroke-width="5"/>'
            '<line x1="196" y1="256" x2="604" y2="256" stroke="#8f5d2c" stroke-width="14" stroke-linecap="round"/>'
            '<circle cx="254" cy="210" r="36" fill="#ff9fb5" stroke="#d9647f" stroke-width="5"/>'
            '<circle cx="242" cy="204" r="4" fill="#4a3423"/><circle cx="266" cy="204" r="4" fill="#4a3423"/>'
            '<path d="M242 220 Q254 232 266 220" fill="none" stroke="#4a3423" stroke-width="3.5" stroke-linecap="round"/>'
            '<circle cx="546" cy="210" r="36" fill="#73c8f2" stroke="#3687b5" stroke-width="5"/>'
            '<circle cx="534" cy="204" r="4" fill="#4a3423"/><circle cx="558" cy="204" r="4" fill="#4a3423"/>'
            '<path d="M534 220 Q546 232 558 220" fill="none" stroke="#4a3423" stroke-width="3.5" stroke-linecap="round"/>'
            '<path d="M400 184 C368 158 368 130 388 122 C397 118 400 128 400 134 C400 128 403 118 412 122 C432 130 432 158 400 184 Z" fill="#ff6b8b"/>'
            '<text x="400" y="218" text-anchor="middle" font-size="20" font-weight="bold" fill="#8a4b24" font-family="sans-serif">你一次 · 我一次</text>'
        ),
        "butterfly": (
            # 4阶段生命周期卡片 + 循环箭头：卵 → 毛毛虫 → 蛹 → 蝴蝶
            '<g fill="#fffdf6" stroke="#e4bc7b" stroke-width="4">'
            '<rect x="108" y="148" width="124" height="148" rx="22"/><rect x="260" y="148" width="124" height="148" rx="22"/>'
            '<rect x="412" y="148" width="124" height="148" rx="22"/><rect x="564" y="148" width="128" height="148" rx="22"/></g>'
            '<ellipse cx="170" cy="208" rx="28" ry="18" fill="#7fd47a"/><circle cx="170" cy="204" r="10" fill="#fff0cf" stroke="#d4a017" stroke-width="3"/>'
            '<g><circle cx="292" cy="212" r="12" fill="#7fd47a"/><circle cx="312" cy="206" r="12" fill="#9ae68f"/><circle cx="332" cy="212" r="12" fill="#7fd47a"/><circle cx="350" cy="204" r="13" fill="#ff9fb5"/></g>'
            '<ellipse cx="474" cy="210" rx="20" ry="34" fill="#d9b484" stroke="#8f5d2c" stroke-width="4"/>'
            '<ellipse cx="608" cy="204" rx="22" ry="18" fill="#ff9fb5" stroke="#d9647f" stroke-width="3"/>'
            '<ellipse cx="648" cy="204" rx="22" ry="18" fill="#ffd75e" stroke="#d4a017" stroke-width="3"/>'
            '<rect x="623" y="186" width="10" height="46" rx="5" fill="#6b4428"/>'
            '<g stroke="#ef7f3a" stroke-width="5" stroke-linecap="round">'
            '<line x1="236" y1="216" x2="256" y2="216"/><line x1="388" y1="216" x2="408" y2="216"/><line x1="540" y1="216" x2="560" y2="216"/></g>'
            '<text x="170" y="276" text-anchor="middle" font-size="18" font-weight="bold" fill="#6b4428" font-family="sans-serif">1. 小卵</text>'
            '<text x="322" y="276" text-anchor="middle" font-size="18" font-weight="bold" fill="#6b4428" font-family="sans-serif">2. 毛毛虫</text>'
            '<text x="474" y="276" text-anchor="middle" font-size="18" font-weight="bold" fill="#6b4428" font-family="sans-serif">3. 小蛹</text>'
            '<text x="628" y="276" text-anchor="middle" font-size="18" font-weight="bold" fill="#6b4428" font-family="sans-serif">4. 花蝴蝶</text>'
        ),
        "dinosaur": (
            # 远古火山 + 可爱恐龙 + 恐龙化石印记
            '<polygon points="540,316 616,162 692,316" fill="#c98b5b" stroke="#8f5d2c" stroke-width="5"/>'
            '<path d="M598 198 L616 162 L634 198 Z" fill="#ff7a45"/>'
            '<circle cx="616" cy="136" r="16" fill="#ffe1a8" opacity="0.85"/>'
            '<ellipse cx="326" cy="244" rx="94" ry="54" fill="#7fd47a" stroke="#4ba557" stroke-width="6"/>'
            '<circle cx="232" cy="186" r="36" fill="#7fd47a" stroke="#4ba557" stroke-width="6"/>'
            '<circle cx="222" cy="178" r="6" fill="#2c2420"/>'
            '<path d="M214 198 Q230 208 244 198" fill="none" stroke="#2c2420" stroke-width="3.5" stroke-linecap="round"/>'
            '<path d="M416 246 L496 220 L432 276 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="5"/>'
            '<rect x="272" y="286" width="26" height="42" rx="10" fill="#4ba557"/>'
            '<rect x="358" y="286" width="26" height="42" rx="10" fill="#4ba557"/>'
            '<ellipse cx="520" cy="296" rx="46" ry="26" fill="#f3dfc1" stroke="#b58d5a" stroke-width="4"/>'
            '<text x="520" y="302" text-anchor="middle" font-size="16" font-weight="bold" fill="#7a5228" font-family="sans-serif">恐龙化石</text>'
        ),
        "digestion": (
            # 食物消化小旅行 3站图解：嘴巴咀嚼 → 小胃袋搅拌 → 吸收营养长高高
            '<rect x="164" y="106" width="472" height="222" rx="42" fill="#fffaf0" stroke="#e4bc7b" stroke-width="6"/>'
            '<circle cx="246" cy="184" r="34" fill="#ffe0e6" stroke="#ef7a96" stroke-width="4"/>'
            '<circle cx="246" cy="184" r="14" fill="#ff6b6b"/>'
            '<text x="246" y="246" text-anchor="middle" font-size="18" font-weight="bold" fill="#8f3d52" font-family="sans-serif">1. 细嚼慢咽</text>'
            '<path d="M286 184 L344 184" stroke="#ff9b45" stroke-width="8" stroke-linecap="round"/>'
            '<ellipse cx="402" cy="196" rx="46" ry="38" fill="#ffd98c" stroke="#d98b24" stroke-width="5"/>'
            '<text x="402" y="203" text-anchor="middle" font-size="18" font-weight="bold" fill="#7a4a12" font-family="sans-serif">小胃袋</text>'
            '<text x="402" y="262" text-anchor="middle" font-size="18" font-weight="bold" fill="#8a5a18" font-family="sans-serif">2. 搅成营养糊</text>'
            '<path d="M454 196 L508 196" stroke="#63cb6d" stroke-width="8" stroke-linecap="round"/>'
            '<rect x="514" y="150" width="90" height="84" rx="22" fill="#d9f6e2" stroke="#4ba557" stroke-width="5"/>'
            '<text x="559" y="198" text-anchor="middle" font-size="20" font-weight="bold" fill="#236b2d" font-family="sans-serif">长高高</text>'
            '<text x="559" y="262" text-anchor="middle" font-size="18" font-weight="bold" fill="#236b2d" font-family="sans-serif">3. 吸收能量</text>'
        ),
        "rocket_eco": (
            # 小火箭飞向星空 + 绿色地球与分类环保箱
            '<path d="M250 108 C288 144 298 198 298 258 L202 258 C202 198 212 144 250 108 Z" fill="#ffffff" stroke="#3f93c4" stroke-width="6"/>'
            '<path d="M250 108 C272 126 284 148 290 166 L210 166 C216 148 228 126 250 108 Z" fill="#ff6b6b"/>'
            '<circle cx="250" cy="204" r="22" fill="#8fd8ff" stroke="#3f93c4" stroke-width="5"/>'
            '<polygon points="202,238 172,284 202,272" fill="#ff6b6b"/><polygon points="298,238 328,284 298,272" fill="#ff6b6b"/>'
            '<polygon points="226,262 250,322 274,262" fill="#ffd75e"/>'
            '<circle cx="430" cy="176" r="56" fill="#6cc4ee" stroke="#3482b0" stroke-width="5"/>'
            '<path d="M398 156 Q424 142 448 166 Q434 196 404 190 Z" fill="#7fd47a"/>'
            '<path d="M446 184 Q472 184 470 210 Q442 218 438 198 Z" fill="#7fd47a"/>'
            '<rect x="524" y="196" width="84" height="106" rx="14" fill="#7fd47a" stroke="#3f914a" stroke-width="5"/>'
            '<rect x="618" y="196" width="84" height="106" rx="14" fill="#6cc4ee" stroke="#3482b0" stroke-width="5"/>'
            '<text x="566" y="256" text-anchor="middle" font-size="18" font-weight="bold" fill="#ffffff" font-family="sans-serif">厨余</text>'
            '<text x="660" y="256" text-anchor="middle" font-size="18" font-weight="bold" fill="#ffffff" font-family="sans-serif">回收</text>'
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
    """生成 800×500 绘本风科普/习惯图解 SVG（纯矢量、零脚本、零外链，上下留足舞台安全区防遮挡）。"""
    safe_title = escape(title[:28])
    safe_sub = escape(subtitle[:42])
    safe_badge = escape(f"{stage} · 第 {week} 周科普图解")
    pills = []
    xs = [166, 400, 634]
    for i, item in enumerate(highlights[:3]):
        cx = xs[i]
        pills.append(
            f'<rect x="{cx - 102}" y="352" width="204" height="42" rx="21" fill="#fffdf6" stroke="#e5bd80" stroke-width="4"/>'
            f'<text x="{cx}" y="380" text-anchor="middle" font-size="18" font-weight="bold" fill="#5e3d21" font-family="sans-serif">{escape(item[:11])}</text>'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">'
        '<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#d7f2ff"/><stop offset="56%" stop-color="#fff8e3"/><stop offset="100%" stop-color="#e3f7d4"/>'
        '</linearGradient></defs>'
        '<rect width="800" height="500" fill="url(#sky)"/>'
        '<circle cx="94" cy="76" r="24" fill="#ffffff" opacity="0.65"/><circle cx="118" cy="72" r="20" fill="#ffffff" opacity="0.65"/>'
        '<circle cx="708" cy="80" r="22" fill="#ffffff" opacity="0.6"/><circle cx="732" cy="76" r="18" fill="#ffffff" opacity="0.6"/>'
        '<path d="M0 398 Q200 364 400 392 T800 384 L800 500 L0 500 Z" fill="#b4e89a" opacity="0.78"/>'
        '<rect x="276" y="22" width="248" height="34" rx="17" fill="#ff9b45"/>'
        f'<text x="400" y="45" text-anchor="middle" font-size="17" font-weight="bold" fill="#ffffff" font-family="sans-serif">{safe_badge}</text>'
        f'<text x="400" y="88" text-anchor="middle" font-size="27" font-weight="bold" fill="#543820" font-family="sans-serif">{safe_title}</text>'
        f'<g transform="translate(116, 36) scale(0.71)">{_scene_illustration(scene_kind)}</g>'
        f'<text x="400" y="332" text-anchor="middle" font-size="19" fill="#6b4b2a" font-family="sans-serif">{safe_sub}</text>'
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
