export const stubsView = `
<section class="view" v-if="tab===8">
  <header class="view-head"><h2>空桩桥</h2><p class="muted">分子标记实验室 · 田间气象站（501）</p></header>
  <div class="callout bad" v-if="molabBridge && molabBridge.blocked">
    <b>正式发证闸：已阻断</b>
    <p class="muted">{{ molabBridge.reason }}</p>
    <p class="tiny">
      空桩 HTTP {{ molabBridge.http_status }} · 桩态 {{ molabBridge.stub_status }}
      · 指纹齐套 {{ molabBridge.fingerprint_ready ? '是' : '否' }}
    </p>
  </div>
  <div class="callout" v-else-if="molabBridge">
    <b>正式发证闸：已通过</b>
    <p class="muted">{{ molabBridge.reason }}</p>
    <p class="tiny" v-if="molabBridge.passed_receipt">
      回执号 {{ molabBridge.passed_receipt.receipt_no }} · 面板 {{ molabBridge.passed_receipt.marker_panel }}
    </p>
  </div>
  <div class="grid-2">
    <div class="panel">
      <h3>分子标记实验室</h3>
      <p class="muted">{{ molabInfo.hint || '加载中…' }}</p>
      <div class="toolbar">
        <select v-model.number="molabProbe.variety_id"><option v-for="v in varieties" :key="v.id" :value="v.id">{{ v.name }}</option></select>
        <button class="btn" v-if="canDispatch" @click="pingMolab">试跑面板</button>
        <button class="btn" @click="loadMolabBridge">读桥态</button>
      </div>
      <p class="hint" v-if="stubMsg">{{ stubMsg }}</p>
      <p class="tiny" v-if="molabBridge">发证判读：{{ molabBridge.fingerprint_ready ? '指纹齐套' : '空桩未通，禁当齐套' }}</p>
    </div>
    <div class="panel">
      <h3>田间气象站</h3>
      <p class="muted">{{ weatherInfo.hint || '加载中…' }}</p>
      <button class="btn" @click="pingWeather">拉取日值</button>
    </div>
  </div>
</section>`;
