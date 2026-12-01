export const auditView = `
<section class="view" v-if="tab===7">
  <header class="view-head"><h2>操作审计</h2><p class="muted">动作留痕与字段变更 · 空桩回执与发证行对读</p></header>
  <div class="callout warn" v-if="molabBridge && molabBridge.blocked">
    当前品种分子标记空桩未通（HTTP {{ molabBridge.http_status }}）：发证相关动作若出现「正式审定发证」应先核对分子标记回执号。
  </div>
  <p class="tiny">对读口径：正式发证审计 detail 须带 molab_receipt_id；空桩 501 只应留「分子标记空桩501」痕，不得出现正式证落库。</p>
  <div class="grid-2">
    <div class="panel">
      <h3>审计日志</h3>
      <table class="data-table">
        <thead><tr><th>动作</th><th>目标</th><th>操作者</th><th>时刻</th></tr></thead>
        <tbody>
          <tr v-for="a in audits" :key="a.id">
            <td>{{ a.action }}</td><td>{{ a.target }}</td><td>{{ a.actor }}</td><td class="muted">{{ a.created_at }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel">
      <h3>变更历史</h3>
      <table class="data-table">
        <thead><tr><th>表</th><th>字段</th><th>旧→新</th><th>操作者</th></tr></thead>
        <tbody>
          <tr v-for="h in history" :key="h.id">
            <td>{{ h.table_name }}</td><td>{{ h.field }}</td>
            <td class="muted">{{ h.old_value }} → {{ h.new_value }}</td><td>{{ h.actor }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</section>`;
