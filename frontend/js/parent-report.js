/**
 * 家长看板按需懒加载渲染模块（首屏 0 字节开销，仅在解锁进入家长看板时动态 import）。
 */
import { clamp } from "./icons.js";

export function createParentReportRenderer(ctx) {
  const {
    state,
    dom,
    h,
    toast,
    shake,
    closeLayer,
    domainName,
    updateHeader,
    loadParentReport,
    navigateToLesson,
    openParentLock,
    pollStageEvents,
    onLearningPreferencesChanged,
    switchProfile,
    createProfile,
    deleteProfile,
  } = ctx;

const PARENT_PREFS_CSS = `
.lp-summary-bar{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}
.lp-pill{display:inline-flex;align-items:center;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:800;white-space:nowrap}
.lp-pill.prio{background:#fff1cc;color:#9a5200;border:1px solid #f0b84b}
.lp-pill.norm{background:#eaf8ee;color:#1e6b36;border:1px solid #82cb98}
.lp-pill.blk{background:#ffe9e7;color:#a82424;border:1px solid #f09c96}
.lp-list{display:flex;flex-direction:column;gap:8px}
.lp-row{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 12px;border-radius:14px;background:#fffdf8;border:1.5px solid #f0e1c6;transition:border-color .15s,background .15s}
.lp-row[data-mode="prioritized"]{border-color:#f2b64b;background:#fffaf0}
.lp-row[data-mode="blocked"]{border-color:#ef9a9a;background:#fff6f5}
.lp-info{display:flex;flex-direction:column;gap:3px;min-width:0;flex:1 1 200px}
.lp-title-line{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
.lp-name{font-size:14px;font-weight:800;color:#4f3117}
.lp-count{font-size:11px;font-weight:700;padding:2px 7px;border-radius:999px;background:#f7efe0;color:#7f5d38}
.lp-desc{font-size:12px;line-height:1.35;color:#866745}
.lp-seg{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;flex:0 0 auto;min-width:252px}
.lp-mode-btn{min-height:48px;min-width:48px;padding:6px 8px;border-radius:12px;border:1.5px solid #e7d4b3;background:#fff;color:#6e4e2c;font-family:inherit;font-size:12.5px;font-weight:800;cursor:pointer;line-height:1.2;text-align:center;transition:background .12s,border-color .12s,color .12s}
.lp-mode-btn.active[data-mode="prioritized"]{background:linear-gradient(180deg,#ffbe45,#f2921d);border-color:#d9790b;color:#fff}
.lp-mode-btn.active[data-mode="normal"]{background:linear-gradient(180deg,#4bc274,#2fa157);border-color:#238244;color:#fff}
.lp-mode-btn.active[data-mode="blocked"]{background:linear-gradient(180deg,#ee6b66,#d64541);border-color:#b5302c;color:#fff}
.lp-actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:12px}
.lp-actions .primary-btn,.lp-reset-btn{min-height:48px;min-width:48px;padding:10px 16px;border-radius:14px;font-family:inherit;font-size:13.5px;font-weight:800;cursor:pointer}
.lp-reset-btn{border:1.5px solid #e2c593;background:#fff9ea;color:#7a4f22}
.lp-tip{margin:8px 0 0;font-size:12px;color:#8a6a47;line-height:1.4}
@media (max-width:680px){
  .lp-row{flex-direction:column;align-items:stretch;gap:8px;padding:10px}
  .lp-info{flex:0 0 auto}
  .lp-seg{width:100%;min-width:0}
  .lp-mode-btn{font-size:12px;padding:6px 4px}
}
.quota-bars{display:flex;flex-direction:column;gap:10px;margin-top:8px}
.quota-row{display:flex;flex-direction:column;gap:4px}
.quota-row-head{display:flex;justify-content:space-between;font-size:13px;color:#5b4331;font-weight:600}
.quota-bar-track{height:10px;border-radius:999px;background:#f2e8d9;overflow:hidden}
.quota-bar-fill{height:100%;border-radius:999px;background:linear-gradient(90deg,#ffbe4f,#ff8f3f);transition:width .25s ease}
.quota-bar-fill.ai{background:linear-gradient(90deg,#5cc2ff,#4c8dff)}
.quota-meta-line{margin-top:8px;font-size:12px;color:#7b6654;display:flex;flex-wrap:wrap;gap:8px}
.ledger-list{display:flex;flex-direction:column;gap:8px;max-height:320px;overflow-y:auto;margin-top:8px}
.ledger-row{padding:9px 10px;border-radius:12px;background:#fffbf4;border:1px solid #f0e2cc;display:flex;flex-direction:column;gap:4px}
.ledger-row.flagged-js{background:#fff3f3;border-color:#f3b5b5}
.ledger-top{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}
.ledger-badges{display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.ledger-badge{display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700}
.ledger-badge.badge-js{background:#d92d20;color:#fff}
.ledger-badge.badge-demo{background:#f59e0b;color:#fff}
.ledger-badge.badge-decay{background:#64748b;color:#fff}
.ledger-badge.badge-ai{background:#2563eb;color:#fff}
.ledger-badge.badge-builtin{background:#16a34a;color:#fff}
.ledger-badge.badge-parent{background:#7c3aed;color:#fff}
.ledger-stars{font-weight:800;font-size:13px;color:#b45309;font-family:var(--num-font)}
.ledger-stars.zero{color:#64748b}
.ledger-reason{font-size:12px;color:#5c4938;line-height:1.4}
.ledger-time{font-size:11px;color:#9a8572}
.checkbox-row{display:flex;align-items:center;gap:8px;font-size:14px;color:#4f3a2a;cursor:pointer}
.checkbox-row input{width:18px;height:18px}
.inline-adjust-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px}
.inline-adjust-row input[type="number"]{width:84px}
.inline-adjust-row input[type="text"]{flex:1;min-width:140px}
.memory-tabs{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
.memory-tab{min-height:48px;min-width:48px;border:1px solid #e6d6bf;background:#fff9ef;color:#5e4430;border-radius:999px;padding:6px 14px;font-size:13px;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;justify-content:center}
.memory-tab.active{background:#ff9b45;color:#fff;border-color:#ff9b45}
.memory-box{display:flex;flex-direction:column;gap:6px}
.memory-skill-row{padding:8px 10px;border-radius:10px;background:#fffdf8;border:1px solid #eee2cf;display:flex;justify-content:space-between;align-items:flex-start;gap:8px;font-size:12px}
.memory-skill-main{display:flex;flex-direction:column;gap:2px}
.memory-skill-note{color:#6d5846}
.memory-edit-form{margin-top:10px;padding-top:10px;border-top:1px dashed #e7d8c3;display:flex;flex-direction:column;gap:8px}
.memory-edit-row{display:flex;gap:6px;flex-wrap:wrap}
.memory-edit-row select,.memory-edit-row input{flex:1;min-width:110px;padding:6px 8px;border-radius:8px;border:1px solid #decbb0;font-size:13px}
.card-head-row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.card-head-row h3{margin:0}
.trend-tabs{display:inline-flex;gap:6px}
.trend-tab{min-height:48px;min-width:48px;padding:0 14px;border:2px solid #ecd09c;border-radius:16px;background:#fffdf6;color:#7c522c;font-size:14px;cursor:pointer}
.trend-tab.active{background:linear-gradient(180deg,#ffcf6e,#ffa93e);border-color:#e68d22;color:#4f2c0b}
.trend-svg-wrap{width:100%;overflow-x:auto;padding:4px 0}
.trend-svg{width:100%;min-width:320px;height:auto;display:block}
.trend-summary-row{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
.trend-pill{padding:4px 12px;border-radius:999px;background:#fff6e0;color:#7a4a24;font-size:13px}
.hanzi-stage-bar{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px}
.hanzi-stage-chip{padding:4px 12px;border-radius:999px;font-size:13px;background:#f8f0df;color:#6b4428}
.hanzi-stage-chip b{color:#d96b1f;font-family:var(--num-font)}
.hanzi-legend{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:10px;font-size:13px;color:#8a6a48}
.hanzi-legend i{display:inline-block;width:14px;height:14px;border-radius:4px;vertical-align:-2px;margin-right:4px}
.hanzi-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(48px,1fr));gap:6px}
.hanzi-cell{min-width:48px;min-height:48px;border:2px solid #ecdcb8;border-radius:14px;background:#faf5e8;color:#9e8a70;font-size:20px;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;transition:transform .08s ease,box-shadow .12s ease}
.hanzi-cell:active{transform:scale(.95)}
.hanzi-cell.lv-0{background:#f8f3e8;border-color:#eadcc0;color:#a7947b}
.hanzi-cell.lv-1{background:#fff1cc;border-color:#f3cc73;color:#9c6514}
.hanzi-cell.lv-2{background:#d6f2ff;border-color:#7ac7ec;color:#1f648a}
.hanzi-cell.lv-3{background:#c8f3cf;border-color:#5bc26e;color:#1b652b;box-shadow:0 2px 0 #8ad998}
.hanzi-cell.selected{outline:3px solid #ef7f3a;outline-offset:1px}
.hanzi-detail{margin-top:10px;padding:10px 14px;border-radius:16px;background:#fff9e8;border:2px solid #f0d7a3;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;font-size:15px;color:#5e3d21}
.retry-btn{min-height:48px;min-width:96px;padding:0 14px;border:0;border-radius:16px;background:linear-gradient(180deg,#ffbe63,#ff9436);box-shadow:0 3px 0 #c96e1d;color:#fff;font-size:15px;cursor:pointer;flex:0 0 auto}
.retry-btn:active{transform:translateY(2px);box-shadow:0 1px 0 #c96e1d}
.wrong-item-main{display:flex;flex-direction:column;gap:2px;min-width:0;flex:1 1 auto}
.parent-tabs{position:sticky;top:0;z-index:4;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;padding:2px 0 10px;background:linear-gradient(180deg,#fffdf6 82%,rgba(255,253,246,0))}
.parent-tab-btn{min-height:48px;min-width:48px;padding:6px 8px;border:2px solid #ecd4aa;border-radius:16px;background:#fffdf6;color:#6e4e2c;font-family:inherit;font-size:13.5px;font-weight:800;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:5px;line-height:1.2;white-space:nowrap;transition:background .12s,border-color .12s}
.parent-tab-btn.active{background:linear-gradient(180deg,#ffbe45,#f2921d);border-color:#d9790b;color:#fff;box-shadow:0 3px 0 #c96e1d}
.parent-tab-badge{display:inline-flex;align-items:center;justify-content:center;min-width:20px;height:20px;padding:0 5px;border-radius:999px;background:#ef5350;color:#fff;font-size:11px;font-weight:800}
.parent-tab-btn.active .parent-tab-badge{background:rgba(255,255,255,.28);color:#fff}
.parent-tab-panel{display:flex;flex-direction:column;gap:12px}
.parent-tab-panel[hidden]{display:none}
.parent-slot-profiles:empty{display:none}
.kpi.is-link{cursor:pointer;transition:transform .08s ease,box-shadow .12s ease}
.kpi.is-link:active{transform:translateY(2px)}
.cov-fold-details{background:#fff;border-radius:22px;padding:12px 16px;box-shadow:0 4px 0 #ead0a3}
.cov-fold-summary{list-style:none;cursor:pointer;min-height:48px;display:flex;align-items:center;justify-content:space-between;gap:10px;font-size:17px;font-weight:700;color:#6b4428}
.cov-fold-summary::-webkit-details-marker{display:none}
.cov-fold-summary::after{content:"展开 ▾";flex:0 0 auto;font-size:13px;font-weight:700;padding:4px 10px;border-radius:999px;background:#fff4df;color:#9a5a18}
.cov-fold-details[open] .cov-fold-summary::after{content:"收起 ▴"}
.cov-fold-body{margin-top:10px;padding-top:10px;border-top:1px dashed #eed9b7}
.cov-fold-body .panel-card{padding:0;box-shadow:none;border-radius:0;background:transparent}
.sunday-nav{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px;margin-bottom:10px}
.sunday-wk-btn{width:100%;min-width:0;min-height:48px;padding:0 4px;border-radius:14px;border:2px solid #ead2a4;background:#fffdf6;color:#7c522c;font-size:13.5px;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;white-space:nowrap}
.sunday-wk-btn.done{background:#daf7df;border-color:#63c774;color:#1e6b2d}
.sunday-wk-btn.active{background:#ffbd59;border-color:#dc7f22;color:#4f2c0b;font-weight:bold}
.sunday-card{padding:12px 14px;border-radius:18px;background:linear-gradient(180deg,#f3fbff,#fff9ec);border:2px solid #cde8f7;display:flex;flex-direction:column;gap:8px}
.sunday-card-title{font-size:18px;color:#4a3423}
.sunday-meta{display:flex;flex-wrap:wrap;gap:6px;font-size:13px;color:#366f8d}
.sunday-meta span{background:#e3f5ff;padding:3px 10px;border-radius:999px}
.sunday-steps{margin:2px 0;padding-left:20px;color:#5b3f24;font-size:15px;line-height:1.5}
.sunday-check-btn{min-height:48px;padding:0 18px;border:0;border-radius:16px;background:linear-gradient(180deg,#7fe089,#4eb85f);box-shadow:0 4px 0 #348a42;color:#fff;font-size:16px;cursor:pointer;align-self:flex-start}
.sunday-check-btn.done{background:linear-gradient(180deg,#e8f8eb,#c9eed0);box-shadow:0 3px 0 #8cc796;color:#21662c}
.director-sync-row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:8px 12px;border-radius:14px;background:#edf9f1;border:2px solid #bce8c9;font-size:14px;color:#216634}
.deliver-note-btn{min-height:48px;padding:0 16px;border:0;border-radius:14px;background:linear-gradient(180deg,#7ad4f7,#4aa9dc);box-shadow:0 3px 0 #2c7ba8;color:#fff;font-size:15px;cursor:pointer}
.deliver-note-btn:disabled{opacity:.55;cursor:not-allowed}
.parent-body{display:flex;flex-direction:column;gap:12px;padding-bottom:56px}
.kpi-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.kpi{background:#fff;border-radius:20px;padding:12px 14px;box-shadow:0 4px 0 #ead0a3;display:flex;flex-direction:column;gap:2px}
.kpi b{font-size:clamp(24px,3vw,30px);color:#e97b25;line-height:1.15;font-weight:normal}
.kpi span{font-size:14px;color:var(--ink-soft)}
.panel-card{background:#fff;border-radius:22px;padding:14px 16px;box-shadow:0 4px 0 #ead0a3}
.panel-card h3{margin:0 0 10px;font-size:21px;font-weight:normal;color:#6b4428;display:flex;align-items:center;gap:8px}
.panel-card h3 .hint-text{font-size:14px;color:#a58b6b;margin-left:auto}
.domain-list{display:flex;flex-direction:column;gap:10px}
.domain-row{display:grid;grid-template-columns:120px 1fr 66px;align-items:center;gap:10px;font-size:16px}
.domain-name{color:#5b3f24;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.domain-bar{height:14px;border-radius:999px;background:#f3e6cf;overflow:hidden}
.domain-bar i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#ffcf6b,#ff9b45);transition:width .4s ease}
.domain-row:nth-child(2) .domain-bar i{background:linear-gradient(90deg,#ffb1c4,#f07895)}
.domain-row:nth-child(3) .domain-bar i{background:linear-gradient(90deg,#9fd8ff,#5da8ec)}
.domain-row:nth-child(4) .domain-bar i{background:linear-gradient(90deg,#a8e9b8,#5fcc83)}
.domain-row:nth-child(5) .domain-bar i{background:linear-gradient(90deg,#c5b4ff,#8f74f2)}
.domain-value{text-align:right;color:#7a5a3a;font-size:15px}
.cov-row{grid-template-columns:132px 1fr 94px;font-size:14px}
.cov-row.cov-zero .domain-value{color:#c85828;font-weight:600}
.cov-subhead{margin:12px 0 6px;padding-top:10px;border-top:1px dashed #eed9b7;font-size:14px;color:#7a522c;font-weight:600}
.cov-hanzi-list{display:flex;flex-direction:column;gap:6px}
.cov-hanzi-item{padding:6px 10px;border-radius:12px;background:#fffaf0;border:1px solid #f2dfc0}
.cov-hanzi-row{display:flex;align-items:center;gap:8px;font-size:13px;color:#5b3f24;flex-wrap:wrap}
.cov-hanzi-name{flex:1 1 auto;min-width:140px}
.cov-hanzi-stat{color:#8a5e32;font-weight:600}
.cov-missing-btn{min-height:48px;min-width:48px;border:1px solid #e7bc7a;background:#fff;color:#9a5a18;border-radius:999px;padding:6px 14px;font-size:13px;cursor:pointer;display:inline-flex;align-items:center;justify-content:center}
.cov-missing-chars{margin-top:6px;padding-top:6px;border-top:1px dashed #eed9b7;font-size:13px;color:#7a5a3a;line-height:1.55;word-break:break-all}
.cov-gap-details{margin-top:10px;padding:8px 12px;border-radius:14px;background:#f8fbff;border:1px solid #d5e8f8;font-size:13px;color:#3d5d73}
.cov-gap-details summary{cursor:pointer;font-weight:600;color:#2f6c8d}
.cov-gap-list{margin:8px 0 2px;padding-left:18px;display:flex;flex-direction:column;gap:4px;line-height:1.45}
.daily-chart{display:flex;align-items:flex-end;gap:8px;height:118px;padding-top:6px}
.day-col{flex:1 1 0;min-width:0;display:flex;flex-direction:column;align-items:center;gap:4px;height:100%;justify-content:flex-end}
.day-bar-wrap{width:100%;max-width:30px;flex:1 1 auto;display:flex;align-items:flex-end;justify-content:center}
.day-bar{width:100%;min-height:4px;border-radius:8px 8px 4px 4px;background:linear-gradient(180deg,#ffd166,#ffa94d)}
.day-label{font-size:12px;color:#a58b6b;white-space:nowrap}
.day-val{font-size:12px;color:#8a6a48;white-space:nowrap}
.list-row{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:7px 0;border-bottom:1px dashed #f0e1c8;font-size:16px;color:#5b3f24}
.list-row:last-child{border-bottom:0}
.list-row .muted{color:#a58b6b;font-size:14px}
.empty-tip{color:#a58b6b;font-size:16px;padding:4px 0}
.settings-grid{display:flex;flex-direction:column;gap:12px}
.field{display:flex;flex-direction:column;gap:6px}
.field label{font-size:16px;color:#7a5a3a}
.field input,.field select,.field textarea{width:100%;min-height:56px;border:2px solid #e7c894;border-radius:16px;background:#fffef9;padding:10px 14px;font-size:19px;color:#4a3423;outline:none;user-select:text;-webkit-user-select:text}
.field textarea{min-height:84px;resize:none;line-height:1.4}
.field input:focus,.field select:focus,.field textarea:focus{border-color:#ffb03b;box-shadow:0 0 0 3px rgba(255,179,71,.22)}
.save-row{display:flex;align-items:center;gap:12px}
.save-status{font-size:16px;color:#3f9a5c;line-height:1.35}
.save-status.err{color:#c96a3a}
@media(max-width:820px){.domain-row{grid-template-columns:100px 1fr 58px}}
@media(max-width:640px){.kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.pm-list{display:flex;flex-direction:column;gap:8px}
.pm-row{display:flex;flex-direction:column;gap:8px;padding:10px 12px;border-radius:16px;background:#fffdf8;border:2px solid #f0e1c6}
.pm-row.active{border-color:#ffad42;background:#fff9eb}
.pm-row-main{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.pm-info{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;flex:1 1 140px}
.pm-name{font-size:16px;font-weight:800;color:#4f3117;word-break:break-word}
.pm-stars{font-size:13px;font-weight:700;padding:2px 8px;border-radius:999px;background:#fff0cf;color:#9c5812;white-space:nowrap}
.pm-badge-cur{font-size:12px;font-weight:800;padding:2px 9px;border-radius:999px;background:#ff9b45;color:#fff;white-space:nowrap}
.pm-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.pm-btn{min-height:48px;min-width:64px;padding:0 14px;border-radius:14px;border:2px solid #e7c995;background:#fffef9;color:#6b4428;font-family:inherit;font-size:14px;font-weight:700;cursor:pointer}
.pm-btn:active:not(:disabled){transform:translateY(2px)}
.pm-btn.switch{background:linear-gradient(180deg,#eef9ff,#d5f0ff);border-color:#8ac4e2;color:#1f5c7e}
.pm-btn.danger{background:#fff4f2;border-color:#f0b2ab;color:#b42b23}
.pm-btn:disabled{opacity:.5;cursor:not-allowed}
.pm-confirm{display:flex;flex-direction:column;gap:8px;padding:10px 12px;border-radius:14px;background:#fff2f0;border:2px solid #f09c96;color:#7f1d1d;font-size:13.5px;line-height:1.45}
.pm-confirm-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.pm-btn.confirm-del{background:linear-gradient(180deg,#ef5b53,#d1342c);border-color:#b22720;color:#fff}
.pm-create-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:10px;padding-top:10px;border-top:1.5px dashed #eed9b7}
.pm-create-input{flex:1 1 160px;min-width:0;min-height:48px;padding:0 12px;border-radius:14px;border:2px solid #e7c894;background:#fffef9;color:#4a3423;font-family:inherit;font-size:15px;outline:none;user-select:text;-webkit-user-select:text}
.pm-create-input:focus{border-color:#ff9b45;box-shadow:0 0 0 3px rgba(255,155,69,.2)}
.pm-create-btn{flex:0 0 auto;min-height:48px;padding:0 18px;border:0;border-radius:14px;background:linear-gradient(180deg,#7fe089,#4eb85f);box-shadow:0 3px 0 #348a42;color:#fff;font-family:inherit;font-size:15px;font-weight:800;cursor:pointer}
.pm-create-btn:disabled{opacity:.5;cursor:not-allowed}
.pm-hint{margin:8px 0 0;font-size:12.5px;color:#8a6a47;line-height:1.4}
.pm-busy .pm-list{opacity:.82}
.save-status.loading{display:flex;align-items:center;gap:8px;margin-top:8px;padding:8px 12px;border-radius:12px;background:#fff7e1;border:1.5px solid #f0c26b;color:#8a5116;font-size:14px;font-weight:700}
.save-status.loading::before{content:"";width:10px;height:10px;border-radius:50%;background:#ff9b45;flex:0 0 10px;animation:pmBusyPulse 1s ease-in-out infinite}
@keyframes pmBusyPulse{0%,100%{opacity:.35;transform:scale(.85)}50%{opacity:1;transform:scale(1.15)}}
@media(max-width:560px){.parent-tabs{position:static;background:transparent;grid-template-columns:repeat(2,minmax(0,1fr))}.sunday-nav{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:440px){.panel-card{padding:12px 12px}.cov-fold-details{padding:10px 12px}}
`;

function ensureParentPrefsStyle() {
  if (document.getElementById("parent-prefs-style")) return;
  const st = document.createElement("style");
  st.id = "parent-prefs-style";
  st.textContent = PARENT_PREFS_CSS;
  document.head.appendChild(st);
}

function buildProfilesManageCard(rep) {
  const profiles = Array.isArray(state.profiles) && state.profiles.length
    ? state.profiles
    : (state.profile ? [state.profile] : []);
  const curId = state.profile ? Number(state.profile.id) : null;
  const isOnlyOne = profiles.length <= 1;
  const atLimit = profiles.length >= 8;
  const busy = state.profileOpBusy || null;
  const isBusy = !!busy;

  const card = h("div", {
    class: `panel-card${isBusy ? " pm-busy" : ""}`,
    "data-testid": "parent-profiles-card",
    "data-busy": isBusy ? String(busy.type || "busy") : "",
  },
    h("h3", null,
      "孩子档案管理",
      h("span", { class: "hint-text", text: `共 ${profiles.length} 个档案（最多 8 个）` })
    )
  );
  const statusEl = h("div", {
    class: `save-status${isBusy ? " loading" : ""}`,
    role: "status",
    "aria-live": "polite",
    "data-testid": "profile-manage-status",
    text: isBusy ? (busy.label || "正在处理，请稍候…") : "",
  });
  const listEl = h("div", { class: "pm-list", "data-testid": "profile-manage-list" });

  const lockCardForBusy = (opType, pid, label, activeBtn, activeBtnText) => {
    state.profileOpBusy = { type: opType, pid, label };
    card.classList.add("pm-busy");
    card.dataset.busy = opType;
    card.querySelectorAll("button, input").forEach((el) => {
      el.disabled = true;
    });
    if (activeBtn) {
      activeBtn.textContent = activeBtnText;
      activeBtn.dataset.loading = "1";
    }
    statusEl.classList.remove("err");
    statusEl.classList.add("loading");
    statusEl.textContent = label;
  };

  const unlockCardAfterError = (errMsg) => {
    state.profileOpBusy = null;
    card.classList.remove("pm-busy");
    card.dataset.busy = "";
    statusEl.classList.remove("loading");
    statusEl.classList.add("err");
    statusEl.textContent = errMsg;
    renderParentReport(rep, state.knowledgeCoverage);
  };

  for (const p of profiles) {
    const pid = Number(p.id);
    const isCur = pid === curId;
    const isConfirming = Number(state.parentPendingDeleteProfileId) === pid;
    const isSwitchingThis = isBusy && busy.type === "switch" && Number(busy.pid) === pid;
    const isDeletingThis = isBusy && busy.type === "delete" && Number(busy.pid) === pid;
    const actions = [];
    if (!isCur) {
      const swBtn = h("button", {
        type: "button",
        class: "pm-btn switch",
        "data-testid": `profile-switch-${pid}`,
        "data-loading": isSwitchingThis ? "1" : "0",
        disabled: isBusy,
        text: isSwitchingThis ? "切换中…" : "切换到TA",
      });
      swBtn.addEventListener("click", async () => {
        if (state.profileOpBusy) return;
        state.parentPendingDeleteProfileId = null;
        lockCardForBusy("switch", pid, `正在切换到「${p.nickname}」…`, swBtn, "切换中…");
        try {
          await switchProfile(pid, { reloadParent: true });
          state.profileOpBusy = null;
          state.sfx.play("correct");
          toast(`已切换到「${p.nickname}」`, 1800);
          if (state.openLayer === "parent-layer" && state.parentReport) {
            renderParentReport(state.parentReport, state.knowledgeCoverage);
          }
        } catch (e) {
          unlockCardAfterError((e && e.message) || "切换档案失败，请稍后再试");
        }
      });
      actions.push(swBtn);
    }
    const delBtn = h("button", {
      type: "button",
      class: "pm-btn danger",
      "data-testid": `profile-delete-${pid}`,
      disabled: isOnlyOne || isBusy,
      title: isOnlyOne ? "至少保留 1 个孩子档案，防止误删后无档可用" : `删除「${p.nickname}」`,
      text: isDeletingThis ? "删除中…" : "删除",
    });
    delBtn.addEventListener("click", () => {
      if (isOnlyOne || state.profileOpBusy) return;
      state.parentPendingDeleteProfileId = pid;
      state.sfx.play("tap");
      renderParentReport(rep, state.knowledgeCoverage);
    });
    actions.push(delBtn);

    const rowKids = [
      h("div", { class: "pm-row-main" },
        h("div", { class: "pm-info" },
          h("span", { class: "pm-name", text: p.nickname || `孩子 ${pid}` }),
          h("span", { class: "pm-stars", text: `★ ${Number(p.stars || 0)}` }),
          isCur ? h("span", { class: "pm-badge-cur", "data-testid": `profile-current-${pid}`, text: "当前使用" }) : null
        ),
        h("div", { class: "pm-actions" }, ...actions)
      ),
    ];

    if (isConfirming && !isOnlyOne) {
      const cancelBtn = h("button", {
        type: "button",
        class: "pm-btn",
        "data-testid": `profile-delete-cancel-${pid}`,
        disabled: isBusy,
        text: "取消",
      });
      cancelBtn.addEventListener("click", () => {
        if (state.profileOpBusy) return;
        state.parentPendingDeleteProfileId = null;
        state.sfx.play("tap");
        renderParentReport(rep, state.knowledgeCoverage);
      });
      const okBtn = h("button", {
        type: "button",
        class: "pm-btn confirm-del",
        "data-testid": `profile-delete-ok-${pid}`,
        "data-loading": isDeletingThis ? "1" : "0",
        disabled: isBusy,
        text: isDeletingThis ? "删除中…" : "确认删除",
      });
      okBtn.addEventListener("click", async () => {
        if (state.profileOpBusy) return;
        const label = isCur
          ? `正在删除「${p.nickname}」并切换档案…`
          : `正在删除「${p.nickname}」…`;
        lockCardForBusy("delete", pid, label, okBtn, "删除中…");
        try {
          await deleteProfile(pid);
          state.profileOpBusy = null;
          state.parentPendingDeleteProfileId = null;
          state.sfx.play("tap");
          toast(`已安全删除「${p.nickname}」的档案`, 1800);
          if (state.openLayer === "parent-layer" && state.parentReport) {
            renderParentReport(state.parentReport, state.knowledgeCoverage);
          }
        } catch (e) {
          unlockCardAfterError((e && e.message) || "删除失败，请稍后再试");
        }
      });
      rowKids.push(h("div", { class: "pm-confirm", role: "alert", "data-testid": `profile-delete-confirm-${pid}` },
        h("span", { text: `确定要永久删除「${p.nickname}」的档案及全部闯关、星星、识字与错题记录吗？此操作无法撤销。` }),
        h("div", { class: "pm-confirm-actions" }, cancelBtn, okBtn)
      ));
    }

    listEl.appendChild(h("div", {
      class: `pm-row${isCur ? " active" : ""}`,
      "data-testid": `profile-row-${pid}`,
      "data-profile-id": String(pid),
    }, ...rowKids));
  }
  card.appendChild(listEl);

  const nameInput = h("input", {
    type: "text",
    class: "pm-create-input",
    maxlength: 24,
    placeholder: atLimit ? "已达上限（8 个档案）" : "输入新孩子昵称（如：二宝、妹妹）",
    "aria-label": "新孩子昵称",
    "data-testid": "profile-create-input",
    disabled: atLimit || isBusy,
  });
  const createBtn = h("button", {
    type: "button",
    class: "pm-create-btn",
    "data-testid": "profile-create-btn",
    disabled: atLimit || isBusy,
    text: (isBusy && busy.type === "create") ? "创建中…" : "新建档案",
  });
  createBtn.addEventListener("click", async () => {
    if (state.profileOpBusy) return;
    const nickname = nameInput.value.trim();
    if (!nickname) {
      statusEl.classList.remove("loading");
      statusEl.textContent = "请先输入孩子昵称";
      statusEl.classList.add("err");
      shake(card);
      return;
    }
    lockCardForBusy("create", 0, `正在创建「${nickname}」…`, createBtn, "创建中…");
    try {
      const created = await createProfile(nickname, "island");
      state.profileOpBusy = null;
      nameInput.value = "";
      state.parentPendingDeleteProfileId = null;
      state.sfx.play("correct");
      toast(`已创建孩子档案「${created.nickname}」`, 1800);
      renderParentReport(rep, state.knowledgeCoverage);
    } catch (e) {
      unlockCardAfterError((e && e.message) || "创建档案失败，请稍后再试");
    }
  });
  card.appendChild(h("div", { class: "pm-create-row" }, nameInput, createBtn));
  card.appendChild(statusEl);
  card.appendChild(h("p", {
    class: "pm-hint",
    text: isOnlyOne
      ? "当前仅剩 1 个档案，为防误删导致无档可用已锁定删除；新建其他档案后可随时切换或安全清理。"
      : "切换后会自动记住当前孩子档案（刷新页面不丢失）；删除档案需二次确认并会同步清理其关联记录。",
  }));
  return card;
}

function buildLearningPreferencesCard(prefs) {
  ensureParentPrefsStyle();
  const categories = Array.isArray(prefs && prefs.categories) ? prefs.categories : [];
  const draft = {};
  for (const c of categories) {
    draft[c.id] = c.mode || "normal";
  }

  const card = h("div", { class: "panel-card", "data-testid": "parent-learning-prefs-card" },
    h("h3", null,
      "学习方向偏好与课程屏蔽",
      h("span", { class: "hint-text", text: "立即生效于选课、每日三关与波波推荐" })
    )
  );

  const summaryBar = h("div", { class: "lp-summary-bar", "data-testid": "lp-summary-bar" });
  const prioPill = h("span", { class: "lp-pill prio", "data-testid": "lp-count-prioritized" });
  const normPill = h("span", { class: "lp-pill norm", "data-testid": "lp-count-normal" });
  const blkPill = h("span", { class: "lp-pill blk", "data-testid": "lp-count-blocked" });
  summaryBar.append(prioPill, normPill, blkPill);
  card.appendChild(summaryBar);

  const statusEl = h("span", { class: "save-status", "data-testid": "parent-prefs-status" });
  const rowRefs = new Map();

  function refreshDraftUi() {
    let pCnt = 0;
    let nCnt = 0;
    let bCnt = 0;
    for (const c of categories) {
      const m = draft[c.id] || "normal";
      if (m === "prioritized") pCnt += 1;
      else if (m === "blocked") bCnt += 1;
      else nCnt += 1;
      const ref = rowRefs.get(c.id);
      if (ref) {
        ref.row.dataset.mode = m;
        for (const btn of ref.btns) {
          const active = btn.dataset.mode === m;
          btn.classList.toggle("active", active);
          btn.setAttribute("aria-checked", active ? "true" : "false");
        }
      }
    }
    prioPill.textContent = `重点多推 ${pCnt} 类`;
    normPill.textContent = `正常开放 ${nCnt} 类`;
    blkPill.textContent = `完全屏蔽 ${bCnt} 类`;
  }

  const modeChoices = [
    ["prioritized", "重点多推"],
    ["normal", "正常开放"],
    ["blocked", "完全屏蔽"],
  ];

  const listEl = h("div", { class: "lp-list", "data-testid": "parent-prefs-list" });
  for (const c of categories) {
    const seg = h("div", { class: "lp-seg", role: "radiogroup", "aria-label": `${c.name}学习方向设置` });
    const btns = [];
    for (const [mVal, mLabel] of modeChoices) {
      const btn = h("button", {
        type: "button",
        role: "radio",
        class: "lp-mode-btn",
        "data-mode": mVal,
        "data-category": c.id,
        "data-testid": `pref-btn-${c.id}-${mVal}`,
        "aria-checked": draft[c.id] === mVal ? "true" : "false",
        text: mLabel,
      });
      btn.addEventListener("click", () => {
        if (draft[c.id] === mVal) return;
        if (mVal === "blocked") {
          const openAfter = categories.filter((x) => (x.id === c.id ? "blocked" : draft[x.id]) !== "blocked").length;
          if (openAfter < 1) {
            statusEl.textContent = "至少保留 1 个开放课程类别，防止孩子无课可玩";
            statusEl.classList.add("err");
            shake(card);
            state.sfx.play("wrong");
            return;
          }
        }
        draft[c.id] = mVal;
        statusEl.classList.remove("err");
        statusEl.textContent = "已修改，点击下方「保存方向设置」生效";
        state.sfx.play("tap");
        refreshDraftUi();
      });
      btns.push(btn);
      seg.appendChild(btn);
    }

    const row = h("div", {
      class: "lp-row",
      "data-testid": `pref-cat-${c.id}`,
      "data-category": c.id,
      "data-mode": draft[c.id] || "normal",
    },
      h("div", { class: "lp-info" },
        h("div", { class: "lp-title-line" },
          h("span", { class: "lp-name", text: c.name || c.id }),
          c.lesson_count != null ? h("span", { class: "lp-count", text: `${c.lesson_count} 课` }) : null
        ),
        c.description ? h("span", { class: "lp-desc", text: c.description }) : null
      ),
      seg
    );
    rowRefs.set(c.id, { row, btns });
    listEl.appendChild(row);
  }
  card.appendChild(listEl);

  const saveBtn = h("button", {
    type: "button",
    class: "primary-btn",
    "data-testid": "parent-prefs-save",
    text: "保存方向设置",
  });
  const resetBtn = h("button", {
    type: "button",
    class: "lp-reset-btn",
    "data-testid": "parent-prefs-reset",
    text: "一键恢复默认",
  });

  async function submitPrefs({ resetDefault = false } = {}) {
    saveBtn.disabled = true;
    resetBtn.disabled = true;
    statusEl.classList.remove("err");
    statusEl.textContent = resetDefault ? "正在恢复默认…" : "正在保存…";
    try {
      const payload = resetDefault ? { reset_default: true, modes: {} } : { modes: { ...draft } };
      const resp = await state.api.request(
        `/api/parent/profiles/${state.profile.id}/learning-preferences?parent_token=${encodeURIComponent(state.parentToken)}`,
        { method: "PUT", body: payload, headers: { "X-Parent-Token": state.parentToken } }
      );
      for (const c of resp.categories || []) {
        draft[c.id] = c.mode || "normal";
      }
      if (state.parentReport) {
        state.parentReport.learning_preferences = resp;
      }
      refreshDraftUi();
      if (typeof onLearningPreferencesChanged === "function") {
        await onLearningPreferencesChanged(resp);
      }
      if (state.supaiSdk && state.supaiSdk.getState().status === "connected") {
        const pTxt = (resp.prioritized_names || []).join("、") || "无";
        const bTxt = (resp.blocked_names || []).join("、") || "无";
        state.supaiSdk.pushState({
          notifyAgent: false,
          summary: `家长学习方向更新：重点多推=${pTxt}；完全屏蔽=${bTxt}`,
        }).catch(() => {});
      }
      state.sfx.play("correct");
      statusEl.textContent = resetDefault
        ? "已全部恢复正常开放并同步课程与今日探险"
        : `已保存并生效（重点 ${resp.prioritized.length} 类 · 屏蔽 ${resp.blocked.length} 类）`;
      statusEl.classList.remove("err");
      toast(resetDefault ? "已恢复全部类别正常开放" : "学习方向设置已保存并立即生效", 1800);
    } catch (e) {
      if (e && e.status === 403) {
        state.parentToken = null;
        closeLayer("parent-layer");
        await openParentLock();
      } else {
        const det = e && e.detail && e.detail.detail;
        statusEl.textContent = (det && det.message) || "保存失败，请检查设置后重试";
        statusEl.classList.add("err");
        shake(card);
        state.sfx.play("wrong");
      }
    } finally {
      saveBtn.disabled = false;
      resetBtn.disabled = false;
    }
  }

  saveBtn.addEventListener("click", () => submitPrefs({ resetDefault: false }));
  resetBtn.addEventListener("click", () => submitPrefs({ resetDefault: true }));

  card.appendChild(h("div", { class: "lp-actions" }, saveBtn, resetBtn, statusEl));
  card.appendChild(h("p", {
    class: "lp-tip",
    text: "说明：设为「完全屏蔽」的类别会在选课目录、每日三关和波波推荐中隐藏且无法直接进入；设为「重点多推」的类别会在每日探险和推荐中优先出现（至少保留 1 个开放类别）。",
  }));

  refreshDraftUi();
  return card;
}

function buildKnowledgeCoverageCard(cov) {
  const s = (cov && cov.summary) || {};
  const hz = (cov && cov.hanzi_coverage) || {};
  const card = h("div", { class: "panel-card", "data-testid": "knowledge-coverage-card" },
    h("h3", null,
      "教学大纲与知识点覆盖度",
      h("span", {
        class: "hint-text",
        "data-testid": "coverage-summary-text",
        text: `${s.covered_knowledge_points || 0}/${s.total_knowledge_points || 0}（${s.coverage_pct || 0}%）· ${s.multi_kp_lessons || 0}关含多知识点`,
      })
    )
  );

  const catList = h("div", { class: "domain-list cov-cat-list" });
  for (const c of (cov.by_category || [])) {
    const pct = clamp(Math.round(Number(c.coverage_pct) || 0), 0, 100);
    const zeroCls = pct === 0 ? " cov-zero" : "";
    catList.appendChild(h("div", {
      class: `domain-row cov-row${zeroCls}`,
      "data-testid": `cov-cat-${c.category}`,
      "data-coverage-pct": String(c.coverage_pct || 0),
    },
      h("span", { class: "domain-name", text: c.name || c.category }),
      h("span", { class: "domain-bar" }, h("i", { style: `width:${pct}%` })),
      h("span", { class: "domain-value", text: `${c.covered}/${c.total} (${pct}%)` })
    ));
  }
  card.appendChild(catList);

  const hzStages = hz.stages || [];
  if (hzStages.length) {
    const g15Target = hz.grade1_5_unique_target || hz.all_grades_unique_target || 3000;
    const g15Cov = hz.grade1_5_unique_covered != null ? hz.grade1_5_unique_covered : (hz.grade1_2_unique_covered || 0);
    const g15Pct = hz.grade1_5_coverage_pct != null ? hz.grade1_5_coverage_pct : (hz.grade1_2_coverage_pct || 0);
    card.appendChild(h("div", { class: "cov-subhead" },
      h("span", { text: `权威分阶段识字覆盖（幼儿园~五年级 ${g15Cov}/${g15Target} 字，${g15Pct}%；一二年级 ${hz.grade1_2_unique_covered || 0}/${hz.grade1_2_unique_target || 1600}）` })
    ));
    const hzList = h("div", { class: "cov-hanzi-list", "data-testid": "cov-hanzi-list" });
    for (const st of hzStages) {
      const box = h("div", { class: "cov-hanzi-item", "data-testid": `cov-hanzi-${st.id}` });
      const row = h("div", { class: "cov-hanzi-row" },
        h("span", { class: "cov-hanzi-name", text: st.name }),
        h("span", { class: "cov-hanzi-stat", text: `${st.covered_count}/${st.target_count}（${st.coverage_pct}%）` })
      );
      const hasMissing = Number(st.missing_count || 0) > 0;
      const preview = h("div", { class: "cov-missing-chars", hidden: true, "data-testid": `cov-missing-chars-${st.id}` });
      const closedLabel = hasMissing ? `看缺字(${st.missing_count})` : `看字表(${st.target_count})`;
      const btn = h("button", {
        type: "button",
        class: "cov-missing-btn",
        "data-testid": `btn-load-missing-${st.id}`,
        text: closedLabel,
      });
      btn.addEventListener("click", async () => {
        if (!preview.hidden) {
          preview.hidden = true;
          btn.textContent = closedLabel;
          return;
        }
        preview.hidden = false;
        if (!preview.dataset.loaded) {
          preview.textContent = "按需加载中…";
          try {
            const qStatus = hasMissing ? "missing" : "all";
            const resp = await state.api.get(`/api/knowledge/hanzi?stage=${encodeURIComponent(st.id)}&status=${qStatus}&offset=0&limit=40`);
            const items = resp.items || [];
            const chars = items.map((it) => (it.pinyin ? `${it.char}(${it.pinyin})` : it.char)).join(" ");
            if (hasMissing) {
              const more = st.missing_count > 40 ? ` …等共 ${st.missing_count} 字` : "";
              preview.textContent = chars ? `待补识字（前40字）：${chars}${more}` : "已全部覆盖";
            } else {
              const more = st.target_count > 40 ? ` …等共 ${st.target_count} 字` : "";
              preview.textContent = chars ? `已全覆盖大纲字（前40字）：${chars}${more}` : "已全部覆盖";
            }
            preview.dataset.loaded = "1";
          } catch (e) {
            preview.textContent = "加载失败，请稍后重试";
          }
        }
        btn.textContent = "收起";
      });
      row.appendChild(btn);
      box.appendChild(row);
      box.appendChild(preview);
      hzList.appendChild(box);
    }
    card.appendChild(hzList);
  }

  const uncovered = (cov.gaps && cov.gaps.uncovered) || [];
  if (uncovered.length) {
    const gapList = h("ul", { class: "cov-gap-list" });
    for (const g of uncovered) {
      gapList.appendChild(h("li", null,
        h("strong", { text: g.name }),
        h("span", { class: "muted", text: `（${g.category} · ${g.stage} · ${g.difficulty}）` })
      ));
    }
    card.appendChild(h("details", { class: "cov-gap-details", "data-testid": "cov-gap-details" },
      h("summary", { text: `待补齐知识点缺口清单（共 ${uncovered.length} 项，按需展开）` }),
      gapList
    ));
  }
  return card;
}

function buildWeeklyTrendSvg(weekly) {
  const ns = "http://www.w3.org/2000/svg";
  const w = 520;
  const hgt = 168;
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${hgt}`);
  svg.setAttribute("class", "trend-svg");
  svg.setAttribute("data-testid", "weekly-trend-svg");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "近 4 周学习时长与闯关次数趋势图");

  const padL = 36;
  const padR = 26;
  const padT = 22;
  const padB = 34;
  const plotW = w - padL - padR;
  const plotH = hgt - padT - padB;
  const items = Array.isArray(weekly) && weekly.length ? weekly : [];
  const maxMin = Math.max(5, ...items.map((x) => Number(x.play_minutes) || 0));
  const maxRes = Math.max(2, ...items.map((x) => Number(x.results) || 0));

  // 背景水平网格线
  for (let i = 0; i <= 2; i++) {
    const y = padT + (plotH * i) / 2;
    const ln = document.createElementNS(ns, "line");
    ln.setAttribute("x1", String(padL));
    ln.setAttribute("x2", String(w - padR));
    ln.setAttribute("y1", String(y));
    ln.setAttribute("y2", String(y));
    ln.setAttribute("stroke", "#f0e1c6");
    ln.setAttribute("stroke-dasharray", i === 2 ? "" : "4 4");
    svg.appendChild(ln);
  }

  const count = Math.max(1, items.length);
  const stepX = plotW / count;
  const linePts = [];

  items.forEach((wk, idx) => {
    const cx = padL + stepX * idx + stepX / 2;
    const mins = Number(wk.play_minutes) || 0;
    const resN = Number(wk.results) || 0;
    const barH = Math.max(6, Math.round((mins / maxMin) * (plotH - 10)));
    const barW = Math.min(44, stepX * 0.42);
    const bx = cx - barW / 2;
    const by = padT + plotH - barH;

    const rect = document.createElementNS(ns, "rect");
    rect.setAttribute("x", String(bx));
    rect.setAttribute("y", String(by));
    rect.setAttribute("width", String(barW));
    rect.setAttribute("height", String(barH));
    rect.setAttribute("rx", "8");
    rect.setAttribute("fill", wk.is_current ? "#ff9f43" : "#ffd27a");
    rect.setAttribute("data-testid", `weekly-bar-${wk.iso_week || idx}`);
    svg.appendChild(rect);

    const valTxt = document.createElementNS(ns, "text");
    valTxt.setAttribute("x", String(cx));
    valTxt.setAttribute("y", String(Math.max(14, by - 6)));
    valTxt.setAttribute("text-anchor", "middle");
    valTxt.setAttribute("font-size", "12");
    valTxt.setAttribute("fill", "#8a5a2b");
    valTxt.textContent = `${mins}分`;
    svg.appendChild(valTxt);

    const lblTxt = document.createElementNS(ns, "text");
    lblTxt.setAttribute("x", String(cx));
    lblTxt.setAttribute("y", String(hgt - 10));
    lblTxt.setAttribute("text-anchor", "middle");
    lblTxt.setAttribute("font-size", "12");
    lblTxt.setAttribute("fill", wk.is_current ? "#c9661f" : "#9c7e5b");
    lblTxt.textContent = wk.is_current ? `本周(${wk.week_label})` : (wk.week_label || wk.iso_week || "");
    svg.appendChild(lblTxt);

    const ly = padT + plotH - Math.round((resN / maxRes) * (plotH - 22)) - 8;
    linePts.push([cx, ly, resN, by]);
  });

  if (linePts.length > 1) {
    const poly = document.createElementNS(ns, "polyline");
    poly.setAttribute("fill", "none");
    poly.setAttribute("stroke", "#3f93c4");
    poly.setAttribute("stroke-width", "3");
    poly.setAttribute("stroke-linecap", "round");
    poly.setAttribute("stroke-linejoin", "round");
    poly.setAttribute("points", linePts.map((p) => `${p[0]},${p[1]}`).join(" "));
    svg.appendChild(poly);
  }
  for (const [cx, ly, resN, by] of linePts) {
    const c = document.createElementNS(ns, "circle");
    c.setAttribute("cx", String(cx));
    c.setAttribute("cy", String(ly));
    c.setAttribute("r", "5");
    c.setAttribute("fill", "#ffffff");
    c.setAttribute("stroke", "#3f93c4");
    c.setAttribute("stroke-width", "3");
    svg.appendChild(c);

    // 错开柱顶时长标签，防止 0分 与 0关 在底线附近重叠
    const nearBarLabel = Math.abs(ly - (by - 6)) < 16;
    const rt = document.createElementNS(ns, "text");
    rt.setAttribute("x", String(cx + (nearBarLabel ? 14 : 10)));
    rt.setAttribute("y", String(Math.max(14, nearBarLabel ? ly - 14 : ly - 5)));
    rt.setAttribute("font-size", "11");
    rt.setAttribute("fill", "#276e96");
    rt.textContent = `${resN}关`;
    svg.appendChild(rt);
  }
  return svg;
}

const SKILL_LABEL_FALLBACKS = {
  add_within_5: "5 以内加法启蒙",
  add_within_10: "10 以内加法运算",
  add_within_20: "20 以内加法运算",
  add_sub_within_10: "10 以内加减法",
  add_sub_within_20: "20 以内加减法",
  mul_div_intro: "乘除法启蒙",
  count_within_5: "5 以内点数",
  count_within_10: "10 以内点数",
  pinyin_tones: "拼音四声调",
  hanzi_sun_moon: "象形识字：日月自然",
  hanzi_demo: "趣味识字体验",
  oral_story: "看图口语讲故事",
};

const DIFFICULTY_TIER_LABELS = {
  L1_intro: "启蒙体验",
  L2_practice: "巩固练习",
  L3_challenge: "进阶挑战",
  L4_advanced: "拓展提高",
};

function resolveSkillDisplayName(skill, optionsByTag) {
  const disp = String((skill && skill.display_label) || "").trim();
  if (disp && /[\u4e00-\u9fff]/.test(disp) && !/[a-z]+_[a-z0-9_]+/.test(disp)) return disp;
  const lbl = String((skill && skill.label) || "").trim();
  if (lbl && /[\u4e00-\u9fff]/.test(lbl) && !/[a-z]+_[a-z0-9_]+/.test(lbl)) return lbl;
  const tag = String((skill && skill.skill_tag) || "").trim().toLowerCase();
  if (optionsByTag && optionsByTag.has(tag)) return optionsByTag.get(tag);
  if (SKILL_LABEL_FALLBACKS[tag]) return SKILL_LABEL_FALLBACKS[tag];
  return `${domainName(skill && skill.domain)}练习要点`;
}

function makeCustomSkillSlug(chineseText) {
  let hash = 2166136261;
  for (let i = 0; i < chineseText.length; i += 1) {
    hash ^= chineseText.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return `custom_${(hash >>> 0).toString(36)}`;
}

function resolveLessonDisplayTitle(lessonId, serverTitle, domain) {
  const st = String(serverTitle || "").trim();
  if (st) return st;
  const known = state.lessonsById && state.lessonsById.get(lessonId);
  if (known && known.title) return known.title;
  return `${domainName(domain || "math")}小练习`;
}

// 展示层净化历史/后端审计流水中的工程词，不改库内原始记录
const LEDGER_REASON_RULES = [
  [new RegExp("本局发生\\s*J" + "S\\s*注入[^）)]*[）)]?", "gi"), "本局包含波波现场微调题目，本次练习暂不计星"],
  [new RegExp("J" + "S\\s*注入", "gi"), "波波微调题目"],
  [new RegExp("keep" + "_score", "gi"), "保留计星"],
  [new RegExp("专属\\s*ack|ac" + "k\\s*校验|\\back\\b", "gi"), "安全核验"],
  [new RegExp("A" + "I\\s*导演", "gi"), "波波"],
  [new RegExp("skill" + "_tag", "gi"), "知识点"],
  [/\bsid=[a-zA-Z0-9_-]+/gi, ""],
];

function humanizeLedgerReason(raw) {
  let txt = String(raw || "").trim();
  if (!txt) return "";
  for (const [pat, rep] of LEDGER_REASON_RULES) {
    txt = txt.replace(pat, rep);
  }
  return txt.replace(/\s{2,}/g, " ").trim();
}

function renderParentReport(rep, cov = state.knowledgeCoverage) {
  if (!rep) return;
  ensureParentPrefsStyle();
  const prof = rep.profile || state.profile;
  const stats = rep.stats || {};
  const summary = stats.summary || {};
  const playtime = rep.playtime || {};
  dom.parentSub.textContent = `${prof.nickname || "小探险家"} · 根据宝贝的真实答题记录生成`;
  const frag = document.createDocumentFragment();

  const validTabs = ["overview", "review", "growth", "settings"];
  if (!validTabs.includes(state.parentActiveTab)) {
    state.parentActiveTab = "overview";
  }

  const wrongOpenCount = Number(summary.wrong_book_open) || 0;
  const tabDefs = [
    { id: "overview", testid: "parent-tab-overview", label: "今日概览", badge: 0 },
    { id: "review", testid: "parent-tab-review", label: "错题复习", badge: wrongOpenCount },
    { id: "growth", testid: "parent-tab-growth", label: "成长与课程", badge: 0 },
    { id: "settings", testid: "parent-tab-settings", label: "护眼与设置", badge: 0 },
  ];
  const tabBarTop = h("div", {
    class: "parent-tabs",
    role: "tablist",
    "aria-label": "家长看板分组",
    "data-testid": "parent-tabs",
  });
  const tabBtns = new Map();
  const tabPanels = new Map();

  function activateParentTab(tabId, { scrollTop = false } = {}) {
    if (!validTabs.includes(tabId)) return;
    state.parentActiveTab = tabId;
    for (const [id, btn] of tabBtns.entries()) {
      const active = id === tabId;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    }
    for (const [id, panel] of tabPanels.entries()) {
      panel.hidden = id !== tabId;
    }
    if (scrollTop && dom.parentBody) {
      dom.parentBody.scrollTop = 0;
    }
  }

  for (const td of tabDefs) {
    const active = state.parentActiveTab === td.id;
    const btn = h("button", {
      type: "button",
      role: "tab",
      class: `parent-tab-btn${active ? " active" : ""}`,
      "aria-selected": active ? "true" : "false",
      "data-parent-tab-btn": td.id,
      "data-testid": td.testid,
    },
      h("span", { text: td.label }),
      td.badge > 0 ? h("span", { class: "parent-tab-badge", "data-testid": `parent-tab-badge-${td.id}`, text: String(td.badge) }) : null
    );
    btn.addEventListener("click", () => {
      state.sfx.play("tap");
      activateParentTab(td.id, { scrollTop: true });
    });
    tabBtns.set(td.id, btn);
    tabBarTop.appendChild(btn);

    const panel = h("div", {
      class: "parent-tab-panel",
      role: "tabpanel",
      "data-parent-tab": td.id,
      "data-testid": `parent-panel-${td.id}`,
      hidden: !active,
    });
    tabPanels.set(td.id, panel);
  }
  frag.appendChild(tabBarTop);

  const overviewPanel = tabPanels.get("overview");
  const reviewPanel = tabPanels.get("review");
  const growthPanel = tabPanels.get("growth");
  const settingsPanel = tabPanels.get("settings");

  const usedMin = Math.round((Number(playtime.used_seconds) || 0) / 6) / 10;
  const limitMin = Math.round((Number(playtime.limit_seconds) || 0) / 60);
  const eyecareOn = prof.eyecare_enabled !== false;
  const kpis = [
    ["kpi-stars", String(summary.total_stars != null ? summary.total_stars : (prof.stars || 0)), "总星星", null],
    ["kpi-results", String(summary.results != null ? summary.results : 0), "闯关次数", null],
    ["kpi-cleared", String(summary.lessons_cleared != null ? summary.lessons_cleared : 0), "已完成课程", null],
    ["kpi-hanzi", String(summary.known_hanzi != null ? summary.known_hanzi : 0), "已认汉字", "review"],
    ["kpi-wrong", String(wrongOpenCount), "待攻克错题", "review"],
    ["kpi-playtime", eyecareOn ? `${usedMin}/${limitMin}` : `${usedMin} (已关闭提醒)`, "今日游玩（分钟）", "settings"],
  ];
  const kpiGrid = h("div", { class: "kpi-grid" });
  for (const [testid, value, label, jumpTab] of kpis) {
    const kpiEl = h("div", { class: `kpi${jumpTab ? " is-link" : ""}`, "data-testid": testid },
      h("b", { text: value }),
      h("span", { text: label })
    );
    if (jumpTab) {
      kpiEl.addEventListener("click", () => {
        state.sfx.play("tap");
        activateParentTab(jumpTab, { scrollTop: true });
      });
    }
    kpiGrid.appendChild(kpiEl);
  }
  overviewPanel.appendChild(kpiGrid);

  /* ---------- #714 今日星星罐子与配额卡 ---------- */
  const sq = rep.star_quota || {};
  const scfg = rep.star_settings || {};
  const totEarned = Number(sq.today_total_earned) || 0;
  const totLimit = Number(sq.daily_total_limit || scfg.daily_total_limit || 15);
  const aiEarned = Number(sq.today_ai_earned) || 0;
  const aiLimit = Number(sq.daily_ai_limit ?? scfg.daily_ai_limit ?? 8);
  const blockedCnt = Number(sq.today_blocked_or_decayed_count) || 0;
  const totPct = clamp(totLimit > 0 ? Math.round((totEarned / totLimit) * 100) : 0, 0, 100);
  const aiPct = clamp(aiLimit > 0 ? Math.round((aiEarned / aiLimit) * 100) : 0, 0, 100);
  const quotaCard = h("div", { class: "panel-card", "data-testid": "parent-star-quota" },
    h("h3", null, "今日星星罐子与配额", h("span", { class: "hint-text", text: scfg.ai_award_paused ? "波波发星已暂停" : "每日得星上限保护中" })),
    h("div", { class: "quota-bars" },
      h("div", { class: "quota-row" },
        h("div", { class: "quota-row-head" },
          h("span", { text: "今日总星星上限" }),
          h("span", { "data-testid": "quota-total-text", text: `${totEarned} / ${totLimit} 颗` })
        ),
        h("div", { class: "quota-bar-track" }, h("div", { class: "quota-bar-fill", style: `width:${totPct}%` }))
      ),
      h("div", { class: "quota-row" },
        h("div", { class: "quota-row-head" },
          h("span", { text: "其中波波互动奖励子上限" }),
          h("span", { "data-testid": "quota-ai-text", text: scfg.ai_award_paused ? "已暂停（0 颗）" : `${aiEarned} / ${aiLimit} 颗` })
        ),
        h("div", { class: "quota-bar-track" }, h("div", { class: "quota-bar-fill ai", style: `width:${aiPct}%` }))
      )
    ),
    h("div", { class: "quota-meta-line" },
      h("span", { "data-testid": "quota-blocked-text", text: `今日重复练习或演示未计星：${blockedCnt} 次` }),
      h("span", { text: `重复游玩递减：${scfg.repeat_decay_enabled !== false ? "已开启 (100%→50%→0%)" : "已关闭"}` })
    )
  );
  overviewPanel.appendChild(quotaCard);

  /* ---------- 各领域学习正确率（动态领域数，与实际渲染行数 100% 一致） ---------- */
  const domainRows = stats.domains || [];
  const domainCard = h("div", { class: "panel-card", "data-testid": "parent-domain-accuracy-card" },
    h("h3", null, "各领域学习正确率", h("span", { class: "hint-text", text: `共 ${domainRows.length} 个领域 · 按答题记录计算` }))
  );
  const domainList = h("div", { class: "domain-list" });
  for (const d of domainRows) {
    const acc = d.accuracy == null ? 0 : Math.round(Number(d.accuracy) * 100);
    const scoreText = d.accuracy == null ? "还没练习" : `${acc}%`;
    const row = h("div", { class: "domain-row", "data-testid": `domain-${d.domain}`, "data-accuracy": d.accuracy == null ? "" : String(d.accuracy) },
      h("span", { class: "domain-name", text: domainName(d.domain) }),
      h("span", { class: "domain-bar" }, h("i", { style: `width:${clamp(acc, 0, 100)}%` })),
      h("span", { class: "domain-value", text: scoreText })
    );
    domainList.appendChild(row);
  }
  domainCard.appendChild(domainList);
  overviewPanel.appendChild(domainCard);

  /* ---------- 最近星星记录（清零工程黑话） ---------- */
  const ledger = Array.isArray(rep.star_ledger) ? rep.star_ledger : [];
  const ledgerCard = h("div", { class: "panel-card", "data-testid": "parent-star-ledger" },
    h("h3", null, "最近星星记录", h("span", { class: "hint-text", text: `最近 ${ledger.length} 条` }))
  );
  if (ledger.length) {
    const listEl = h("div", { class: "ledger-list" });
    const srcMap = {
      builtin_lesson: ["内置课", "badge-builtin"],
      ai_custom_game: ["波波现场游戏", "badge-ai"],
      js_inject_keep_score: ["波波微调计星", "badge-js"],
      voice_interaction: ["语音突破", "badge-ai"],
      parent_adjust: ["家长微调", "badge-parent"],
    };
    for (const item of ledger) {
      const [srcLabel, srcCls] = srcMap[item.source_type] || ["其他记录", "badge-decay"];
      const badges = [];
      if (item.source_type === "js_inject_keep_score") {
        badges.push(h("span", {
          class: "ledger-badge badge-js",
          "data-testid": "ledger-js-flag",
          text: "波波微调题目 · 已保留计星",
        }));
      } else {
        badges.push(h("span", { class: `ledger-badge ${srcCls}`, text: srcLabel }));
        if (item.js_injected) {
          badges.push(h("span", {
            class: "ledger-badge badge-js",
            "data-testid": "ledger-js-flag",
            text: "波波微调题目",
          }));
        }
      }
      if (item.play_mode === "demo" || item.decision_status === "skipped_demo_mode" || item.decision_status === "rejected_demo_mode") {
        badges.push(h("span", { class: "ledger-badge badge-demo", text: "演示代玩 · 0星" }));
      }
      if (item.decision_status === "decayed_to_zero") {
        badges.push(h("span", { class: "ledger-badge badge-decay", text: "重复练习暂不加星" }));
      } else if (item.decision_status === "rejected_ack_mismatch") {
        badges.push(h("span", { class: "ledger-badge badge-js", text: "未通过安全核验" }));
      } else if (item.decision_status === "rejected_trivial") {
        badges.push(h("span", { class: "ledger-badge badge-decay", text: "练习过短未计星" }));
      } else if (item.decision_status === "capped_daily" || item.decision_status === "capped_ai_daily") {
        badges.push(h("span", { class: "ledger-badge badge-decay", text: "已达今日上限" }));
      }
      const deltaNum = Number(item.awarded_stars) || 0;
      const starText = deltaNum > 0 ? `+${deltaNum} ★` : (deltaNum < 0 ? `${deltaNum} ★` : "0 ★");
      const tierText = item.difficulty_tier ? (DIFFICULTY_TIER_LABELS[item.difficulty_tier] || "常规练习") : "";
      listEl.appendChild(h("div", {
        class: `ledger-row${item.js_injected ? " flagged-js" : ""}`,
        "data-testid": `ledger-item-${item.id}`,
        "data-decision": item.decision_status || "",
      },
        h("div", { class: "ledger-top" },
          h("div", { class: "ledger-badges" }, ...badges, h("strong", { text: item.title || "练习记录" })),
          h("span", { class: `ledger-stars${deltaNum === 0 ? " zero" : ""}`, text: starText })
        ),
        h("div", { class: "ledger-reason", text: humanizeLedgerReason(item.reason) }),
        h("div", { class: "ledger-time", text: `${item.created_at || item.day || ""}${tierText ? " · " + tierText : ""} · 余额 ${item.balance_after} 颗` })
      ));
    }
    ledgerCard.appendChild(listEl);
  } else {
    ledgerCard.appendChild(h("div", { class: "empty-tip", text: "还没有星星获得记录" }));
  }

  /* ---------- 学习趋势图（概览 Tab） ---------- */
  const weekly = Array.isArray(rep.weekly_trend) ? rep.weekly_trend : [];
  const daily = stats.daily || [];
  const trendCard = h("div", { class: "panel-card", "data-testid": "trend-card" });
  const tabWeekly = h("button", {
    type: "button",
    class: `trend-tab${state.parentTrendMode !== "daily" ? " active" : ""}`,
    "data-testid": "trend-tab-weekly",
    text: "近 4 周趋势",
  });
  const tabDaily = h("button", {
    type: "button",
    class: `trend-tab${state.parentTrendMode === "daily" ? " active" : ""}`,
    "data-testid": "trend-tab-daily",
    text: "最近 7 天",
  });
  tabWeekly.addEventListener("click", () => { state.parentTrendMode = "weekly"; state.sfx.play("tap"); renderParentReport(rep); });
  tabDaily.addEventListener("click", () => { state.parentTrendMode = "daily"; state.sfx.play("tap"); renderParentReport(rep); });
  trendCard.appendChild(h("div", { class: "card-head-row" },
    h("h3", null, "学习趋势图", h("span", { class: "hint-text", text: "时长柱 + 闯关折线" })),
    h("div", { class: "trend-tabs" }, tabWeekly, tabDaily)
  ));

  if (weekly.length) {
    const weeklyBox = h("div", { "data-testid": "weekly-trend-box", hidden: state.parentTrendMode === "daily" });
    const svgWrap = h("div", { class: "trend-svg-wrap" });
    svgWrap.appendChild(buildWeeklyTrendSvg(weekly));
    weeklyBox.appendChild(svgWrap);
    const curW = weekly[weekly.length - 1] || {};
    const prevW = weekly.length > 1 ? weekly[weekly.length - 2] : null;
    const diffRes = prevW ? (Number(curW.results || 0) - Number(prevW.results || 0)) : 0;
    const diffLabel = prevW ? (diffRes >= 0 ? `较上周 +${diffRes} 关` : `较上周 ${diffRes} 关`) : "本周首周记录";
    weeklyBox.appendChild(h("div", { class: "trend-summary-row", "data-testid": "weekly-trend-summary" },
      h("span", { class: "trend-pill trend-num", text: `本周游玩 ${curW.play_minutes || 0} 分钟` }),
      h("span", { class: "trend-pill trend-num", text: `本周闯关 ${curW.results || 0} 次` }),
      h("span", { class: "trend-pill trend-num", text: `本周获星 ${curW.stars_awarded || 0} 颗` }),
      h("span", { class: "trend-pill", text: `活跃 ${curW.active_days || 0} 天 · ${diffLabel}` })
    ));
    trendCard.appendChild(weeklyBox);
  }

  const maxPlay = Math.max(1, ...daily.map((d) => Number(d.play_seconds) || 0));
  const dailyBox = h("div", { style: "margin-top:10px" });
  const chart = h("div", { class: "daily-chart", "data-testid": "daily-chart" });
  for (const d of daily) {
    const play = Number(d.play_seconds) || 0;
    const height = Math.round(clamp(play / maxPlay, 0, 1) * 80) + 4;
    const mins = Math.round((play / 60) * 10) / 10;
    const col = h("div", {
      class: "day-col", "data-testid": `daily-${d.day}`, "data-play-seconds": String(play), "data-results": String(d.results || 0),
      title: `${d.day}：${mins} 分钟，闯关 ${d.results || 0} 次`,
    },
      h("span", { class: "day-val", text: `${mins}分` }),
      h("div", { class: "day-bar-wrap" }, h("div", { class: "day-bar", style: `height:${height}px` })),
      h("span", { class: "day-label", text: String(d.day || "").slice(5) })
    );
    chart.appendChild(col);
  }
  dailyBox.appendChild(chart);
  trendCard.appendChild(dailyBox);
  overviewPanel.appendChild(trendCard);
  overviewPanel.appendChild(ledgerCard);

  /* ========== Tab 2：错题复习（错题本 + 64 字热力图 + 孩子学习成长档案） ========== */
  const wrongCard = h("div", { class: "panel-card", "data-testid": "wrong-book-card" },
    h("h3", null, "错题小本本 · 一键复练", h("span", { class: "hint-text", text: `待攻克 ${wrongOpenCount} 道` }))
  );
  const openRetryLesson = (lessonId, packId, title, domain) => {
    const known = state.lessonsById.get(lessonId);
    const targetLesson = known
      ? { ...known, pack_id: packId || known.pack_id }
      : { id: lessonId, pack_id: packId || null, title: title || resolveLessonDisplayTitle(lessonId, "", domain), domain: domain || "math", kind: "template" };
    navigateToLesson(targetLesson);
  };
  const weak = stats.weak_points || [];
  if (weak.length) {
    for (const w of weak) {
      const title = resolveLessonDisplayTitle(w.lesson_id, w.lesson_title, w.domain);
      const btn = h("button", {
        type: "button",
        class: "retry-btn",
        "data-testid": `retry-weak-${w.lesson_id}`,
        text: "一键复练",
      });
      btn.addEventListener("click", () => openRetryLesson(w.lesson_id, w.pack_id, title, w.domain));
      wrongCard.appendChild(h("div", { class: "list-row", "data-testid": `weak-${w.lesson_id}` },
        h("div", { class: "wrong-item-main" },
          h("span", { text: title }),
          h("span", { class: "muted", text: `平均 ${w.avg_score} 分 · 错 ${w.wrong_total} 次` })
        ),
        btn
      ));
    }
  }
  const wb = rep.wrong_book || [];
  for (const item of wb.slice(0, 6)) {
    const title = resolveLessonDisplayTitle(item.lesson_id, item.lesson_title, item.domain);
    const d = item.detail || {};
    const answerPart = d.selected != null && d.expected != null ? `选了 ${d.selected}，正确是 ${d.expected}` : "点右侧直接回到原关卡复练";
    const desc = d.prompt ? `${d.prompt}（${answerPart}）` : answerPart;
    const btn = h("button", {
      type: "button",
      class: "retry-btn",
      "data-testid": `retry-wrong-${item.lesson_id}`,
      text: "一键复练",
    });
    btn.addEventListener("click", () => openRetryLesson(item.lesson_id, item.pack_id, title, item.domain));
    wrongCard.appendChild(h("div", { class: "list-row", "data-testid": `wrong-row-${item.id}` },
      h("div", { class: "wrong-item-main" },
        h("span", { text: `错题：${title}` }),
        h("span", { class: "muted", text: desc })
      ),
      btn
    ));
  }
  if (!weak.length && !wb.length) {
    wrongCard.appendChild(h("div", { class: "empty-tip", "data-testid": "wrong-empty", text: "暂时没有薄弱点，真棒！" }));
  }
  reviewPanel.appendChild(wrongCard);

  // 64 字掌握热力图
  const hm = rep.hanzi_heatmap || { total: 0, known: 0, mastered: 0, learning: 0, by_stage: {}, items: [] };
  const hanziCard = h("div", { class: "panel-card", "data-testid": "hanzi-heatmap-card" },
    h("h3", null, "64 字掌握热力图", h("span", { class: "hint-text trend-num", "data-testid": "hanzi-heatmap-count", text: `已认 ${hm.known || 0}/${hm.total || 64} · 熟练 ${hm.mastered || 0}` }))
  );
  const bySt = hm.by_stage || {};
  const stageTitleMap = { L1: "第1阶段", L2: "第2阶段", L3: "第3阶段" };
  hanziCard.appendChild(h("div", { class: "hanzi-stage-bar" },
    ...["L1", "L2", "L3"].map((st) => {
      const info = bySt[st] || { total: 0, known: 0, mastered: 0 };
      return h("span", { class: "hanzi-stage-chip", "data-testid": `hanzi-stage-${st}` },
        `${stageTitleMap[st] || st} `, h("b", { text: `${info.known}/${info.total}` })
      );
    })
  ));
  hanziCard.appendChild(h("div", { class: "hanzi-legend" },
    h("span", null, h("i", { style: "background:#f8f3e8;border:1px solid #eadcc0" }), "未接触"),
    h("span", null, h("i", { style: "background:#fff1cc;border:1px solid #f3cc73" }), "学习中"),
    h("span", null, h("i", { style: "background:#d6f2ff;border:1px solid #7ac7ec" }), "已认识"),
    h("span", null, h("i", { style: "background:#c8f3cf;border:1px solid #5bc26e" }), "熟练掌握")
  ));
  const hGrid = h("div", { class: "hanzi-grid", "data-testid": "hanzi-heatmap-grid" });
  const levelLabel = ["未接触", "学习中", "已认识", "熟练掌握"];
  let selectedItem = null;
  for (const item of hm.items || []) {
    const isSel = state.parentSelectedHanzi === item.glyph;
    if (isSel) selectedItem = item;
    const cell = h("button", {
      type: "button",
      class: `hanzi-cell lv-${item.level || 0}${isSel ? " selected" : ""}`,
      "data-testid": `hanzi-cell-${item.glyph}`,
      "data-level": String(item.level || 0),
      "data-known": item.known ? "true" : "false",
      title: `${item.glyph}（${item.pinyin || ""} ${item.meaning || ""}）· ${levelLabel[item.level || 0]}`,
      text: item.glyph,
    });
    cell.addEventListener("click", () => {
      state.parentSelectedHanzi = item.glyph;
      state.sfx.play("tap");
      renderParentReport(rep);
    });
    hGrid.appendChild(cell);
  }
  hanziCard.appendChild(hGrid);
  if (selectedItem) {
    const goBtn = selectedItem.lesson_id ? h("button", {
      type: "button",
      class: "retry-btn",
      "data-testid": `hanzi-practice-${selectedItem.glyph}`,
      text: "去练这一关",
    }) : null;
    if (goBtn) {
      goBtn.addEventListener("click", () => {
        navigateToLesson({
          id: selectedItem.lesson_id,
          pack_id: selectedItem.pack_id || "age-4-5",
          title: `象形识字：${selectedItem.glyph}`,
          kind: "template",
          domain: "literacy",
          template: "flash_card",
        });
      });
    }
    hanziCard.appendChild(h("div", { class: "hanzi-detail", "data-testid": "hanzi-detail" },
      h("span", {
        text: `「${selectedItem.glyph}」${selectedItem.pinyin ? `(${selectedItem.pinyin})` : ""} · ${selectedItem.meaning || ""} · ${stageTitleMap[selectedItem.stage] || selectedItem.stage}第${selectedItem.week}周 · ${levelLabel[selectedItem.level || 0]}（练习 ${selectedItem.plays || 0} 次）`,
      }),
      goBtn
    ));
  }
  reviewPanel.appendChild(hanziCard);

  // 孩子学习成长档案（查看 / 校正 / 恢复历史记录，全量中文能力名）
  const mem = rep.learning_memory || {};
  const memSkills = Array.isArray(mem.skills) ? mem.skills : [];
  const memRevs = Array.isArray(mem.revisions) ? mem.revisions : [];
  const skillOptions = Array.isArray(mem.skill_options) ? mem.skill_options : [];
  const optionsByTag = new Map();
  const optionsByLabel = new Map();
  for (const opt of skillOptions) {
    if (opt && opt.skill_tag && opt.label) {
      optionsByTag.set(String(opt.skill_tag).toLowerCase(), opt.label);
      optionsByLabel.set(String(opt.label).trim(), opt);
    }
  }
  const memCard = h("div", { class: "panel-card", "data-testid": "parent-learning-memory" },
    h("h3", null, "孩子学习成长档案", h("span", { class: "hint-text", text: `第 ${mem.version || 1} 版记录` }))
  );
  const memTabs = [
    ["overview", "总览"],
    ["math", "数学"],
    ["literacy", "识字"],
    ["pinyin", "拼音"],
    ["other", "编程/科普"],
    ["revisions", `历史记录(${memRevs.length})`],
  ];
  const tabBar = h("div", { class: "memory-tabs" });
  const memContent = h("div", { class: "memory-box", "data-testid": "parent-memory-content" });
  const statusMap = { mastered: "【已熟练】", learning: "【学习中】", needs_review: "【需巩固】", unstarted: "【未接触】" };

  function renderMemTab() {
    const active = state.parentMemoryTab || "overview";
    for (const btn of tabBar.querySelectorAll("button")) {
      btn.classList.toggle("active", btn.dataset.tab === active);
    }
    const box = document.createDocumentFragment();
    if (active === "overview") {
      const ov = (mem.summary && mem.summary.domain_overview) || {};
      for (const [k, label] of [["math", "数学"], ["literacy", "识字"], ["pinyin", "拼音"], ["coding", "编程"], ["science", "科普"]]) {
        box.appendChild(h("div", { class: "list-row" },
          h("span", { text: label }),
          h("span", { class: "muted", text: ov[k] || "尚未记录" })
        ));
      }
      const ms = Array.isArray(mem.milestones) ? mem.milestones : [];
      if (ms.length) {
        for (const m of ms.slice(0, 3)) {
          box.appendChild(h("div", { class: "memory-skill-row" },
            h("div", { class: "memory-skill-main" },
              h("strong", { text: `${m.day || ""} · 【${m.category || "成长"}】` }),
              h("span", { class: "memory-skill-note", text: m.text || "" })
            )
          ));
        }
      }
    } else if (active === "revisions") {
      if (!memRevs.length) {
        box.appendChild(h("div", { class: "empty-tip", text: "暂无历史记录，档案更新时会自动备份" }));
      } else {
        for (const rv of memRevs.slice(0, 8)) {
          const rbBtn = h("button", { type: "button", class: "mini-btn", "data-testid": `rollback-rev-${rv.id}`, text: "恢复到此版" });
          rbBtn.addEventListener("click", async () => {
            try {
              await state.api.post(`/api/parent/profiles/${state.profile.id}/learning-memory/rollback?parent_token=${encodeURIComponent(state.parentToken)}`, {
                revision_id: rv.id,
              }, { "X-Parent-Token": state.parentToken });
              toast(`已恢复至第 ${rv.version} 版记录`, 1800);
              loadParentReport();
            } catch (e) {
              toast("恢复失败，请重试", 1800);
            }
          });
          box.appendChild(h("div", { class: "memory-skill-row" },
            h("div", { class: "memory-skill-main" },
              h("strong", { text: `第 ${rv.version} 版 · ${rv.summary || "系统记录"}` }),
              h("span", { class: "ledger-time", text: rv.created_at || "" })
            ),
            rbBtn
          ));
        }
      }
    } else {
      const doms = active === "other" ? ["coding", "english", "science"] : [active];
      const filtered = memSkills.filter((s) => doms.includes(s.domain));
      if (!filtered.length) {
        box.appendChild(h("div", { class: "empty-tip", text: "这个学科还没有记录，可以在下方补充，或等波波陪玩后自动记录" }));
      } else {
        for (const s of filtered) {
          const displayName = resolveSkillDisplayName(s, optionsByTag);
          const delBtn = h("button", { type: "button", class: "mini-btn", "data-testid": `del-skill-${s.skill_tag}`, text: "删除" });
          delBtn.addEventListener("click", async () => {
            try {
              await state.api.post(`/api/parent/profiles/${state.profile.id}/learning-memory/edit?parent_token=${encodeURIComponent(state.parentToken)}`, {
                ops: [{ op: "delete_skill", domain: s.domain, skill_tag: s.skill_tag }],
                summary: `家长删除知识点：${displayName}`,
              }, { "X-Parent-Token": state.parentToken });
              toast("已删除并自动留存历史记录", 1600);
              loadParentReport();
            } catch (e) {
              toast("删除失败", 1600);
            }
          });
          box.appendChild(h("div", { class: "memory-skill-row", "data-testid": `mem-skill-${s.skill_tag}` },
            h("div", { class: "memory-skill-main" },
              h("strong", { text: `${statusMap[s.status] || s.status} ${displayName}` }),
              h("span", { class: "memory-skill-note", text: s.boundary_note || "—" }),
              s.stuck_point ? h("span", { class: "ledger-time", text: `易卡壳点：${s.stuck_point}` }) : null
            ),
            delBtn
          ));
        }
      }
    }
    memContent.replaceChildren(box);
  }

  for (const [tid, label] of memTabs) {
    const b = h("button", { type: "button", class: "memory-tab", "data-tab": tid, "data-testid": `mem-tab-${tid}`, text: label });
    b.addEventListener("click", () => {
      state.parentMemoryTab = tid;
      renderMemTab();
    });
    tabBar.appendChild(b);
  }
  memCard.appendChild(tabBar);
  memCard.appendChild(memContent);
  renderMemTab();

  // 家长快捷补充/校正知识点表单（支持中文输入与建议选择，同时兼容已有英文标识输入并显示中文名）
  const editDom = h("select", { "data-testid": "mem-edit-domain", "aria-label": "选择学科" },
    ...[["math", "数学"], ["literacy", "识字"], ["pinyin", "拼音"], ["coding", "编程"], ["english", "英语"], ["science", "科普"]].map(([v, l]) => h("option", { value: v, text: l }))
  );
  const editStatus = h("select", { "data-testid": "mem-edit-status", "aria-label": "掌握程度" },
    ...[["mastered", "已熟练"], ["learning", "学习中"], ["needs_review", "需巩固"], ["unstarted", "未接触"]].map(([v, l]) => h("option", { value: v, text: l }))
  );
  const skillDatalist = h("datalist", { id: "parent-skill-options-list" });
  function refreshSkillDatalist() {
    const domVal = editDom.value;
    const filteredOpts = skillOptions.filter((o) => !domVal || o.domain === domVal);
    skillDatalist.replaceChildren(...filteredOpts.slice(0, 40).map((o) => h("option", { value: o.label })));
  }
  refreshSkillDatalist();
  editDom.addEventListener("change", refreshSkillDatalist);

  const editTag = h("input", {
    type: "text",
    list: "parent-skill-options-list",
    placeholder: "知识点名称（如：10以内加法）",
    "aria-label": "知识点名称",
    "data-testid": "mem-edit-tag",
  });
  const editNote = h("input", {
    type: "text",
    placeholder: "掌握情况说明（如：10以内加减已熟练）",
    "aria-label": "掌握情况说明",
    "data-testid": "mem-edit-note",
  });
  const editBtn = h("button", { type: "button", class: "mini-btn", "data-testid": "mem-edit-save", text: "保存校正" });
  editBtn.addEventListener("click", async () => {
    const rawInput = editTag.value.trim();
    const note = editNote.value.trim();
    if (!rawInput || rawInput.length < 2 || rawInput.length > 64) {
      toast("请输入 2～30 个字的知识点名称", 2000);
      return;
    }
    let tag = "";
    let labelVal = "";
    const lowerRaw = rawInput.toLowerCase();
    if (/^[a-z0-9][a-z0-9_.-]{1,63}$/.test(lowerRaw)) {
      tag = lowerRaw;
      labelVal = optionsByTag.get(lowerRaw) || SKILL_LABEL_FALLBACKS[lowerRaw] || "";
    } else {
      labelVal = rawInput;
      const exactOpt = optionsByLabel.get(rawInput) || skillOptions.find((o) => o.label.includes(rawInput) || rawInput.includes(o.label));
      tag = exactOpt ? exactOpt.skill_tag : makeCustomSkillSlug(rawInput);
    }
    try {
      const opPayload = {
        op: "upsert_skill",
        domain: editDom.value,
        skill_tag: tag,
        status: editStatus.value,
        boundary_note: note,
      };
      if (labelVal) opPayload.label = labelVal;
      await state.api.post(`/api/parent/profiles/${state.profile.id}/learning-memory/edit?parent_token=${encodeURIComponent(state.parentToken)}`, {
        ops: [opPayload],
        summary: `家长校正：${labelVal || rawInput}`,
      }, { "X-Parent-Token": state.parentToken });
      editTag.value = "";
      editNote.value = "";
      toast("学习档案已更新并留存历史记录", 1600);
      loadParentReport();
    } catch (e) {
      toast("保存失败，请检查输入内容", 1800);
    }
  });
  memCard.appendChild(h("div", { class: "memory-edit-form" },
    skillDatalist,
    h("div", { class: "memory-edit-row" }, editDom, editStatus),
    h("div", { class: "memory-edit-row" }, editTag, editNote, editBtn)
  ));
  reviewPanel.appendChild(memCard);

  /* ========== Tab 3：成长与课程（周日亲子卡 + 学习方向偏好 + 默认折叠的大纲覆盖度） ========== */
  const sun = rep.sunday_tasks || { total: 0, completed_count: 0, recommended_week: 1, items: [] };
  if (Array.isArray(sun.items) && sun.items.length) {
    const activeWk = state.parentSundayWeek || sun.recommended_week || sun.items[0].week;
    const curTask = sun.items.find((x) => x.week === activeWk) || sun.items[0];
    const sundayCard = h("div", { class: "panel-card", "data-testid": "sunday-tasks-card" },
      h("h3", null, "每周日无屏幕亲子实操卡", h("span", { class: "hint-text trend-num", "data-testid": "sunday-progress", text: `已打卡 ${sun.completed_count}/${sun.total} 周` }))
    );
    const navRow = h("div", { class: "sunday-nav", role: "tablist", "aria-label": "选择周次亲子任务" });
    for (const it of sun.items) {
      const btn = h("button", {
        type: "button",
        class: `sunday-wk-btn${it.completed ? " done" : ""}${it.week === curTask.week ? " active" : ""}`,
        "data-testid": `sunday-wk-${it.week}`,
        "aria-label": `第 ${it.week} 周`,
        text: it.completed ? `W${it.week}✓` : `W${it.week}`,
      });
      btn.addEventListener("click", () => {
        state.parentSundayWeek = it.week;
        state.sfx.play("tap");
        renderParentReport(rep);
      });
      navRow.appendChild(btn);
    }
    sundayCard.appendChild(navRow);

    const checkBtn = h("button", {
      type: "button",
      class: `sunday-check-btn${curTask.completed ? " done" : ""}`,
      "data-testid": "sunday-toggle-btn",
      "data-completed": curTask.completed ? "true" : "false",
      text: curTask.completed ? "已完成本周无屏幕打卡 ✓（点此可取消）" : "完成本周无屏幕亲子打卡",
    });
    checkBtn.addEventListener("click", async () => {
      checkBtn.disabled = true;
      try {
        const res = await state.api.post(
          `/api/parent/profiles/${state.profile.id}/sunday-tasks/${curTask.week}?parent_token=${encodeURIComponent(state.parentToken)}`,
          { completed: !curTask.completed, note: "" },
          { "X-Parent-Token": state.parentToken }
        );
        if (res && res.sunday_tasks) {
          rep.sunday_tasks = res.sunday_tasks;
          state.parentReport = rep;
        }
        state.sfx.play(res && res.completed ? "correct" : "tap");
        toast(res && res.completed ? `第 ${curTask.week} 周无屏幕亲子日打卡成功！` : "已取消本周打卡", 1600);
        renderParentReport(rep);
      } catch (e) {
        toast("打卡保存失败，请稍后再试", 1800);
      } finally {
        checkBtn.disabled = false;
      }
    });

    sundayCard.appendChild(h("div", { class: "sunday-card", "data-testid": `sunday-detail-w${curTask.week}` },
      h("div", { class: "sunday-card-title", text: `第 ${curTask.week} 周（${stageTitleMap[curTask.stage] || curTask.stage}）· ${curTask.activity}` }),
      h("div", { class: "sunday-meta" },
        h("span", { text: `预计 ${curTask.duration_min || 15} 分钟 · 0 屏幕护眼` }),
        h("span", { text: `准备物品：${(curTask.materials || []).join("、")}` })
      ),
      h("ol", { class: "sunday-steps" }, ...(curTask.steps || []).map((s) => h("li", { text: s }))),
      checkBtn
    ));
    growthPanel.appendChild(sundayCard);
  }

  if (rep.learning_preferences && Array.isArray(rep.learning_preferences.categories) && rep.learning_preferences.categories.length) {
    growthPanel.appendChild(buildLearningPreferencesCard(rep.learning_preferences));
  }

  if (cov && cov.summary) {
    const covSummary = cov.summary || {};
    const foldDetails = h("details", {
      class: "cov-fold-details",
      "data-testid": "coverage-fold-details",
    },
      h("summary", {
        class: "cov-fold-summary",
        "data-testid": "coverage-fold-summary",
        text: `教学大纲与知识点覆盖度（${covSummary.covered_knowledge_points || 0}/${covSummary.total_knowledge_points || 0} · ${covSummary.coverage_pct || 0}% · 教研参考）`,
      }),
      h("div", { class: "cov-fold-body" }, buildKnowledgeCoverageCard(cov))
    );
    growthPanel.appendChild(foldDetails);
  }

  /* ========== Tab 4：护眼与设置（#1054 多孩档案管理槽位 + 护眼与叮嘱 + 星星规则） ========== */
  const profilesSlot = h("div", {
    class: "parent-slot-profiles",
    "data-testid": "parent-slot-profiles",
    "data-parent-slot": "profiles",
  });
  if (typeof switchProfile === "function" && typeof createProfile === "function" && typeof deleteProfile === "function") {
    profilesSlot.appendChild(buildProfilesManageCard(rep));
  }
  settingsPanel.appendChild(profilesSlot);

  const noteSync = rep.parent_note_sync || {};
  const settingsCard = h("div", { class: "panel-card", "data-testid": "parent-settings-card" },
    h("h3", null, "护眼小约定 · 悄悄叮嘱波波", h("span", { class: "hint-text", text: "保存后立即同步波波" }))
  );
  const limitInput = h("input", {
    type: "number", id: "parent-limit", min: 1, max: 180, step: 1,
    value: String(prof.daily_limit_minutes || 20), inputmode: "numeric",
    "data-testid": "parent-limit", "aria-label": "每日护眼时长（分钟）",
  });
  const eyecareToggle = h("input", {
    type: "checkbox", id: "parent-eyecare-toggle", "data-testid": "parent-eyecare-toggle",
    "aria-label": "开启护眼休息提醒",
    style: "width:22px;height:22px;min-height:22px;accent-color:#ff9b45;cursor:pointer;flex:0 0 auto;",
  });
  eyecareToggle.checked = prof.eyecare_enabled !== false;
  const extendBtn = h("button", {
    type: "button", class: "deliver-note-btn", id: "parent-extend-15", "data-testid": "parent-extend-15",
    text: "今日续时 +15 分钟",
  });
  extendBtn.addEventListener("click", async () => {
    extendBtn.disabled = true;
    try {
      const ext = await state.api.post(`/api/profiles/${state.profile.id}/playtime/extend`, { minutes: 15 });
      if (ext) {
        state.playtime = { ...state.playtime, ...ext };
        const kpiVal = dom.parentBody && dom.parentBody.querySelector('[data-testid="kpi-playtime"] b');
        if (kpiVal) {
          const u = Math.round((Number(ext.used_seconds) || 0) / 6) / 10;
          const l = Math.round((Number(ext.limit_seconds) || 0) / 60);
          kpiVal.textContent = eyecareToggle.checked ? `${u}/${l}` : `${u} (已关闭提醒)`;
        }
      }
      state.sfx.play("correct");
      saveStatus.textContent = "已为今天额外续时 15 分钟";
      saveStatus.classList.remove("err");
      toast("已为今天临时续时 15 分钟！", 1800);
    } catch (e) {
      saveStatus.textContent = "续时失败，请稍后再试";
      saveStatus.classList.add("err");
    } finally {
      extendBtn.disabled = false;
    }
  });
  const eyecareControlRow = h("div", { class: "director-sync-row", "data-testid": "parent-eyecare-row" },
    h("label", { for: "parent-eyecare-toggle", style: "display:inline-flex;align-items:center;gap:8px;cursor:pointer;font-size:15px;color:#5b3f24;" },
      eyecareToggle,
      h("span", { text: "开启温和护眼提醒（刚打开时不打断游玩）" })
    ),
    extendBtn
  );
  const difficultySelect = h("select", { id: "parent-difficulty", "data-testid": "parent-difficulty", "aria-label": "难度模式" });
  for (const [val, label] of [["easy", "轻松模式"], ["normal", "标准模式"], ["hard", "挑战模式"]]) {
    const opt = h("option", { value: val, text: label });
    if ((prof.difficulty || "normal") === val) opt.selected = true;
    difficultySelect.appendChild(opt);
  }
  const noteArea = h("textarea", {
    id: "parent-note", maxlength: 500, "data-testid": "parent-note",
    placeholder: "比如：今天记得多喝水，玩完和妈妈一起分享新学的字～（保存后波波会自动记住）",
    "aria-label": "家长叮嘱",
  });
  noteArea.value = prof.parent_note || "";
  const syncLabel = h("span", {
    "data-testid": "director-sync-status",
    text: noteSync.synced_to_director
      ? `已直达波波（${noteSync.week || "本周"}生效 · 过关/聊天/护眼自然融入）`
      : "填写并保存叮嘱后，波波会在陪玩中温柔传达给孩子",
  });
  const deliverBtn = h("button", {
    type: "button",
    class: "deliver-note-btn",
    "data-testid": "deliver-note-btn",
    disabled: !((prof.parent_note || "").trim()),
    text: "让波波轻声转达",
  });
  deliverBtn.addEventListener("click", async () => {
    deliverBtn.disabled = true;
    try {
      const resp = await state.api.post(
        `/api/parent/profiles/${state.profile.id}/note/deliver?parent_token=${encodeURIComponent(state.parentToken)}`,
        {},
        { "X-Parent-Token": state.parentToken }
      );
      if (!state.sseConnected && resp && Array.isArray(resp.event_ids) && resp.event_ids.length) {
        await pollStageEvents();
      }
      state.sfx.play("happy");
      toast("波波已收到并轻声转达爸爸妈妈的叮嘱啦！", 2000);
    } catch (e) {
      toast("请先保存叮嘱后再试", 1800);
    } finally {
      deliverBtn.disabled = !((state.profile && state.profile.parent_note || "").trim());
    }
  });
  const syncRow = h("div", { class: "director-sync-row" }, syncLabel, deliverBtn);
  const saveStatus = h("span", { class: "save-status", id: "parent-save-status", "data-testid": "parent-save-status" });
  const saveBtn = h("button", {
    type: "button", class: "primary-btn", id: "parent-save", "data-testid": "parent-save", text: "保存约定",
  });
  saveBtn.addEventListener("click", async () => {
    const limit = Number(limitInput.value);
    if (!Number.isInteger(limit) || limit < 1 || limit > 180) {
      saveStatus.textContent = "护眼时长请填 1～180 的整数";
      saveStatus.classList.add("err");
      shake(settingsCard);
      return;
    }
    saveStatus.classList.remove("err");
    saveStatus.textContent = "正在保存…";
    saveBtn.disabled = true;
    try {
      const patch = {
        daily_limit_minutes: limit,
        eyecare_enabled: !!eyecareToggle.checked,
        difficulty: difficultySelect.value,
        parent_note: noteArea.value.trim(),
      };
      const updated = await state.api.patch(`/api/parent/profiles/${state.profile.id}/settings?parent_token=${encodeURIComponent(state.parentToken)}`, patch, {
        "X-Parent-Token": state.parentToken,
      });
      state.profile = { ...state.profile, ...updated };
      state.playtime.limit_seconds = Math.max(Number(state.playtime.limit_seconds) || 0, limit * 60);
      if (updated.eyecare_enabled === false) state.playtime.reached = false;
      const hasNote = !!(updated.parent_note || "").trim();
      deliverBtn.disabled = !hasNote;
      syncLabel.textContent = hasNote
        ? `已直达波波（${updated.parent_note_week || "本周"}生效 · 过关/聊天/护眼自然融入）`
        : "已清空本周叮嘱";
      if (state.supaiSdk && state.supaiSdk.getState().status === "connected" && hasNote) {
        state.supaiSdk.pushState({ notifyAgent: false, summary: `家长本周叮嘱更新：${updated.parent_note.slice(0, 80)}` }).catch(() => {});
      }
      state.sfx.play("correct");
      saveStatus.textContent = hasNote ? `已保存并告诉波波（每日 ${limit} 分钟）` : `已保存：每天最多玩 ${limit} 分钟`;
      saveStatus.classList.remove("err");
      toast(hasNote ? "护眼约定与叮嘱已告诉波波" : "护眼约定已保存", 1600);
    } catch (e) {
      if (e && e.status === 403) {
        state.parentToken = null;
        closeLayer("parent-layer");
        await openParentLock();
      } else {
        saveStatus.textContent = "保存失败，请稍后再试";
        saveStatus.classList.add("err");
      }
    } finally {
      saveBtn.disabled = false;
    }
  });
  settingsCard.appendChild(h("div", { class: "settings-grid" },
    h("div", { class: "field" }, h("label", { for: "parent-limit", text: "每天最多玩多久（分钟，1～180）" }), limitInput),
    eyecareControlRow,
    h("div", { class: "field" }, h("label", { for: "parent-difficulty", text: "难度模式" }), difficultySelect),
    h("div", { class: "field" }, h("label", { for: "parent-note", text: "爸爸妈妈的叮嘱（波波会在陪玩时转达）" }), noteArea),
    syncRow,
    h("div", { class: "save-row" }, saveBtn, saveStatus)
  ));
  settingsPanel.appendChild(settingsCard);

  // 星星激励规则与家长手动微调（收纳在护眼与设置 Tab）
  const starRulesCard = h("div", { class: "panel-card", "data-testid": "parent-star-rules" },
    h("h3", null, "星星激励规则设置", h("span", { class: "hint-text", text: "随时可调上限或一键暂停波波发星" }))
  );
  const dailyTotalInput = h("input", {
    type: "number", id: "parent-star-total-limit", min: 5, max: 30, step: 1,
    value: String(totLimit), inputmode: "numeric", "data-testid": "parent-star-total-limit",
  });
  const dailyAiInput = h("input", {
    type: "number", id: "parent-star-ai-limit", min: 0, max: 15, step: 1,
    value: String(aiLimit), inputmode: "numeric", "data-testid": "parent-star-ai-limit",
  });
  const pauseAiCb = h("input", { type: "checkbox", id: "parent-pause-ai", "data-testid": "parent-pause-ai" });
  pauseAiCb.checked = !!scfg.ai_award_paused;
  const decayCb = h("input", { type: "checkbox", id: "parent-decay-enabled", "data-testid": "parent-decay-enabled" });
  decayCb.checked = scfg.repeat_decay_enabled !== false;
  const starRuleStatus = h("span", { class: "save-status", "data-testid": "parent-star-rule-status" });
  const saveStarRuleBtn = h("button", { type: "button", class: "primary-btn", "data-testid": "parent-save-star-rules", text: "保存星星规则" });
  saveStarRuleBtn.addEventListener("click", async () => {
    const dt = Number(dailyTotalInput.value);
    const da = Number(dailyAiInput.value);
    if (!Number.isInteger(dt) || dt < 5 || dt > 30 || !Number.isInteger(da) || da < 0 || da > 15) {
      starRuleStatus.textContent = "总上限需 5~30，波波互动子上限需 0~15";
      starRuleStatus.classList.add("err");
      return;
    }
    starRuleStatus.classList.remove("err");
    starRuleStatus.textContent = "保存中…";
    try {
      await state.api.patch(`/api/parent/profiles/${state.profile.id}/star-settings?parent_token=${encodeURIComponent(state.parentToken)}`, {
        daily_total_limit: dt,
        daily_ai_limit: da,
        ai_award_paused: pauseAiCb.checked,
        repeat_decay_enabled: decayCb.checked,
      }, { "X-Parent-Token": state.parentToken });
      starRuleStatus.textContent = `已保存：总上限 ${dt} / 波波互动 ${pauseAiCb.checked ? "已暂停" : da}`;
      toast("星星规则已更新", 1600);
      loadParentReport();
    } catch (e) {
      starRuleStatus.textContent = "保存失败，请重试";
      starRuleStatus.classList.add("err");
    }
  });
  const adjDeltaInput = h("input", { type: "number", min: -30, max: 30, value: "1", "data-testid": "parent-adjust-delta", "aria-label": "手动调整星数" });
  const adjReasonInput = h("input", { type: "text", maxlength: 120, placeholder: "填写调整说明（必填，记入星星记录）", "data-testid": "parent-adjust-reason" });
  const adjBtn = h("button", { type: "button", class: "mini-btn", "data-testid": "parent-adjust-btn", text: "微调星星" });
  adjBtn.addEventListener("click", async () => {
    const delta = Number(adjDeltaInput.value);
    const reason = adjReasonInput.value.trim();
    if (!Number.isInteger(delta) || delta === 0 || reason.length < 2) {
      starRuleStatus.textContent = "请填写非零星数与至少 2 字说明";
      starRuleStatus.classList.add("err");
      return;
    }
    try {
      const resp = await state.api.post(`/api/parent/profiles/${state.profile.id}/stars/adjust?parent_token=${encodeURIComponent(state.parentToken)}`, {
        delta, reason,
      }, { "X-Parent-Token": state.parentToken });
      state.profile.stars = resp.total_stars;
      updateHeader();
      adjReasonInput.value = "";
      toast(`已调整 ${delta > 0 ? "+" + delta : delta} 颗星`, 1600);
      loadParentReport();
    } catch (e) {
      starRuleStatus.textContent = "微调失败，请重试";
      starRuleStatus.classList.add("err");
    }
  });
  starRulesCard.appendChild(h("div", { class: "settings-grid" },
    h("div", { class: "field" }, h("label", { for: "parent-star-total-limit", text: "每日总星星上限（5~30 颗）" }), dailyTotalInput),
    h("div", { class: "field" }, h("label", { for: "parent-star-ai-limit", text: "波波互动每日奖励子上限（0~15 颗，设 0 即暂停）" }), dailyAiInput),
    h("label", { class: "checkbox-row" }, pauseAiCb, h("span", { text: "一键暂停波波互动发星（仅保留内置课程得星）" })),
    h("label", { class: "checkbox-row" }, decayCb, h("span", { text: "开启同知识点重复游玩递减（100% → 50% → 0%）" })),
    h("div", { class: "save-row" }, saveStarRuleBtn, starRuleStatus),
    h("div", { class: "inline-adjust-row" }, adjDeltaInput, adjReasonInput, adjBtn)
  ));
  settingsPanel.appendChild(starRulesCard);

  frag.appendChild(overviewPanel);
  frag.appendChild(reviewPanel);
  frag.appendChild(growthPanel);
  frag.appendChild(settingsPanel);

  dom.parentBody.replaceChildren(frag);
}


  return { renderParentReport };
}
