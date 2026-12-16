<template>
  <aside class="work-dock" :class="{expanded:store.open}" aria-label="待处理项目">
    <button ref="openButton" v-show="!store.open" type="button" class="work-tab" aria-controls="work-panel"
            :aria-expanded="store.open" aria-label="展开待处理项目" @click="openFromTab">
      <span class="work-tab-text">待处理项目</span>
      <span v-if="store.plan?.items.length" class="work-tab-count">{{ store.plan.items.length }}</span>
    </button>
    <Transition name="work-slide" appear>
      <div v-show="store.open" id="work-panel" class="work-panel" :inert="!store.open">
      <header class="work-heading" :class="{refreshing:loading}">
        <strong>待处理项目</strong>
        <span v-if="loading" class="muted" role="status">更新中…</span>
        <el-button ref="closeButton" aria-label="收起待处理项目" text @click="closePanel">收起 ›</el-button>
      </header>
      <div v-if="loadFailed" class="work-retry" role="alert">
        清单加载失败，请重新加载。<el-button text type="primary" @click="refresh">重试</el-button>
      </div>
      <div v-if="panelMounted" v-show="!loadFailed" class="work-body" :aria-busy="loading" :inert="loading">
        <el-button v-if="auth.canManageLab" class="new-plan-large" type="primary" @click="newPlan">＋ 新建处理清单</el-button>
        <el-radio-group v-model="viewScope" class="scope-switch"><el-radio-button v-if="auth.canManageLab" value="mine">我的品系</el-radio-button><el-radio-button value="all">当天全部汇总（只读）</el-radio-button></el-radio-group>
        <el-radio-group v-model="store.buildingId" class="scope-switch" aria-label="处理楼栋">
          <el-radio-button value="housing">饲养区处理</el-radio-button><el-radio-button value="observation">观察区处理</el-radio-button>
        </el-radio-group>
        <el-calendar v-memo="[calendarDate,calendarCounts]" v-model="calendarDate" class="work-calendar">
          <template #date-cell="{data}"><button class="calendar-cell" :aria-label="data.day" @click="selectDay(data.day)">{{ Number(data.day.slice(-2)) }}<small v-if="calendarCounts[data.day]">{{ calendarCounts[data.day] }}份</small></button></template>
        </el-calendar>
        <section v-if="viewScope==='all'" class="daily-summary">
          <h3>{{ selectedDay }} · {{ shownDay?.label || '全部品系' }}</h3><p class="muted">所有已登录成员均可查看、复制。登记结果请返回“我的品系”。</p>
          <el-button :disabled="!shownDay?.markdown" @click="copyDay">复制本楼汇总</el-button><el-button :disabled="!shownDay?.markdown" @click="downloadDay">下载 MD</el-button>
          <p v-if="shownDay&&!shownDay.plans.length" class="muted">当天本楼暂无处理清单。</p>
          <div class="md-render" v-html="dailyMarkdown"></div>
        </section>
        <div v-if="viewScope==='mine'" class="plan-selector">
          <el-select v-model="selectedId" aria-label="处理清单" placeholder="选择已保存清单" @change="loadPlan">
            <el-option v-for="p in dayPlans" :key="p.id" :value="p.id" :label="`${p.scheduled_on} · ${p.strains.join('/')} ${p.archived?'（归档）':''}`" />
          </el-select>
          <el-button @click="newPlan">＋ 新建</el-button>
        </div>

        <template v-if="store.plan&&planBuilding&&viewScope==='mine'">
          <section class="plan-hero">
            <div class="hero-top">
              <div class="hero-date">
                <span class="hero-day">{{ store.plan.scheduled_on }}</span>
                <span class="hero-week">{{ weekday }}</span>
              </div>
              <div class="hero-tags">
                <span class="hero-label" :class="{tuesday:store.plan.is_tuesday}">{{ store.plan.schedule_label }}</span>
                <span v-if="store.plan.archived" class="hero-archived">已归档</span>
              </div>
            </div>
            <div class="hero-strains"><span v-for="s in store.plan.strains" :key="s" class="strain-chip">{{ s }}</span></div>
            <p v-if="planBuilding.assignment" class="hero-hint">{{ planBuilding.assignment }}</p>
            <div class="hero-counts">
              <button v-for="s in sections" :key="s.kind" type="button" class="count-pill" :class="{empty:!itemsFor(s.kind).length}" :style="kindStyle(s.kind)" @click="jumpTo(s.kind)">
                <b>{{ itemsFor(s.kind).length }}</b><span>{{ s.label }}</span>
              </button>
            </div>
            <p class="hero-hint">这里只显示你负责品系的项目；同品系负责人可共同登记。当天全部汇总供所有成员只读复制。登记实际结果后才会更新档案。</p>
          </section>

          <div v-if="planBuilding.warnings.length" class="warn-box" role="alert">
            <strong>⚠ 发送前请核对 {{ planBuilding.warnings.length }} 项</strong>
            <ul><li v-for="w in planBuilding.warnings" :key="w">{{ w }}</li></ul>
          </div>

          <p v-if="store.plan.can_manage_plan" class="muted">两栋楼的项目可分别登记。整份清单归档请在首页点击「此清单已完成」。</p>
          <section v-if="store.plan.can_manage_plan" class="status-grid">
            <div v-for="s in statusKinds" :key="s.kind" class="status-tile" :class="{done:!!statusOf(s.kind)?.at}">
              <span class="tile-label">{{ s.label }}</span>
              <span class="tile-state">{{ statusOf(s.kind)?.at ? '✓ '+s.done : s.pending }}</span>
              <small class="tile-time">{{ statusOf(s.kind)?.at ? statusOf(s.kind).at.replace('T',' ').slice(0,16) : '尚未登记' }}</small>
              <el-button v-if="s.kind==='email'||!store.plan.execution_closed||store.plan.execution_closed.legacy" size="small" :type="statusOf(s.kind)?.at?'':'primary'" plain @click="openStatus(s.kind)">{{ statusOf(s.kind)?.at?'更新 / 更正':'手动登记' }}</el-button>
            </div>
          </section>
          <el-alert v-if="store.plan.status_data?.changed_since_email" class="block-alert" title="登记发送后清单有变更，请核对是否需要补发邮件。" type="warning" :closable="false" show-icon />
          <details v-if="store.plan.status_data?.events?.length" class="status-log">
            <summary>状态登记与反馈记录（{{ store.plan.status_data.events.length }}）</summary>
            <p v-for="(e,i) in store.plan.status_data.events" :key="i" class="status-history"><b>{{ e.kind==='email'?'邮件':'处理' }} · {{ e.at?'已登记':'已撤回' }}</b> · {{ e.by }}<br><small>{{ (e.at||e.recorded_at).replace('T',' ').slice(0,16) }}</small><br>{{ e.note }}</p>
          </details>

          <div class="work-actions">
            <el-button v-if="!store.plan.archived" type="primary" class="add-button" @click="beginItem({kind:'feedback'})">＋ 添加项目</el-button>
            <div class="action-group">
              <el-button v-if="auth.canManageLab&&!store.plan.archived&&!store.plan.execution_closed&&!statusOf('processing')?.at" :disabled="busy" @click="openCarryover">复制以前未完成项</el-button>
              <el-button :disabled="busy" @click="refresh">刷新</el-button>
              <el-button :disabled="busy" @click="copyMd">复制本楼正文</el-button>
              <el-button :disabled="busy" @click="exportMd">下载 MD</el-button>
            </div>
          </div>
          <el-alert v-if="!store.plan.is_tuesday" class="block-alert" title="剪尾通常安排在周二；如有需要也可手动加入。" type="info" :closable="false" />

          <el-tabs v-model="tab" class="work-tabs">
            <el-tab-pane :label="`处理项目（${planBuilding.progress.recorded}/${planBuilding.progress.total} 项已登记）`" name="items">
              <section v-for="(section,si) in sections" :key="section.kind" :ref="el=>sectionRefs[section.kind]=el" class="work-section" :style="kindStyle(section.kind)">
                <h4 class="section-title"><span class="section-no">{{ si+1 }}</span>{{ section.label }}<span class="section-count">{{ itemsFor(section.kind).length }}</span></h4>
                <p v-if="!itemsFor(section.kind).length&&!(section.kind==='feedback'&&planBuilding.breeding.length)" class="section-empty">{{ section.kind==='tail'?'本次未安排，可按需添加':'本次无' }}</p>
                <article v-for="(item,i) in itemsFor(section.kind)" :key="item.key" class="item-card" :class="{flagged:item.warnings.length}">
                  <div class="item-head">
                    <span class="item-index">{{ i+1 }}</span>
                    <span class="item-loc">
                      <span v-if="item.place.area" class="loc-area">{{ item.place.area }}</span>
                      <span class="loc-coord" :class="{pending:item.place.pending}">{{ item.place.coord }}</span>
                      <span class="loc-cage">{{ item.place.cage }}</span>
                    </span>
                  </div>
                  <p class="item-action"><template v-if="item.section==='takeout'&&item.action.startsWith('带出 ')"><strong class="takeout-emphasis">带出</strong>{{ item.action.slice(2) }}</template><template v-else-if="item.section==='split'&&item.action.includes('分入新增笼位-【')">{{ item.action.split('新增笼位-',1)[0] }}<strong class="new-cage-emphasis">新增笼位</strong>{{ item.action.slice(item.action.indexOf('新增笼位-')+4) }}</template><template v-else>{{ item.action }}</template><span v-if="item.action.includes('本笼清空')" class="clearance-badge">本笼清空</span><span v-if="item.result" class="result-badge" :class="item.result.state">{{ item.result.state==='done'?'✓ 已完成':'未完成 · 已登记' }}<template v-if="item.member_keys.length===1"> {{ item.result.on_date }}</template></span></p>
                  <div v-if="item.notes.length" class="item-notes"><span v-for="n in item.notes" :key="n" class="note-chip">{{ n }}</span></div>
                  <p v-for="w in item.warnings" :key="w" class="item-warn">⚠ {{ w }}</p>
                  <component :is="item.member_keys.length>1?'details':'div'" :key="store.plan.id+':'+store.buildingId" class="saved-item-details"
                             @toggle="showMembers($event,item.key)">
                    <summary v-if="item.member_keys.length>1">逐项登记与记录（{{ item.member_keys.length }} 项）</summary>
                    <div v-for="member in (item.member_keys.length===1||mountedGroups.has(item.key)?item.members:[])" :key="member.key" class="saved-item">
                      <small v-if="item.member_keys.length>1">{{ member.mouse_codes.join('、') }} <template v-if="member.result">· {{ member.result.on_date }} · {{ member.result.state==='done'?'已完成':'未完成' }}</template></small>
                      <div v-if="member.result?.state==='not_done'&&member.result.note" class="item-notes"><span class="note-chip">未完成原因：{{ member.result.note }}</span></div>
                      <div v-if="member.result?.state==='done'&&member.result.summary?.length" class="item-notes"><span v-for="n in member.result.summary" :key="n" class="note-chip">{{ n }}</span></div>
                      <p v-if="member.result?.ear_tag_notice" class="item-warn">{{ member.result.ear_tag_notice }}</p>
                      <div class="item-actions">
                        <el-button v-if="!member.result&&!store.plan.execution_closed" size="small" type="success" plain @click="openComplete(member)">登记结果</el-button>
                        <el-button v-if="member.can_set_quantity" size="small" type="primary" plain @click="quantity(member.litter_id)">补实际数量</el-button>
                        <el-button v-if="!store.plan.archived&&!store.plan.execution_closed&&!member.result" size="small" type="primary" text :disabled="busy" @click="editItem(member)">修改</el-button>
                        <el-button v-if="!store.plan.archived&&!member.result" size="small" type="danger" text :disabled="busy" @click="remove(member)">删除</el-button>
                      </div>
                    </div>
                  </component>
                </article>
                <div v-if="section.kind==='feedback'&&planBuilding.breeding.length" class="breeding-lines"><p>请反馈以下笼位的新生情况：</p><p v-for="b in planBuilding.breeding" :key="b.strain"><b>{{ b.strain }}：</b>{{ b.cages.map(c=>c.label).join('、') }}</p></div>
              </section>
              <section class="work-section" style="--accent:#475569;--accent-bg:#f1f5f9">
                <h4 class="section-title"><span class="section-no">{{ sections.length+1 }}</span>常规检查</h4>
                <p class="section-empty">检查小鼠数量、状态、饮水和饲料。</p>
              </section>
              <section class="work-section feeding-section" style="--accent:#a16207;--accent-bg:#fefce8">
                <h4 class="section-title"><span class="section-no">{{ sections.length+2 }}</span>高脂补充<span class="section-count">{{ planBuilding.feeding.filter(f=>f.included).length }}</span></h4>
                <div v-for="c in planBuilding.feeding" :key="c.cage_id" class="feeding-item" :class="{off:!c.included}">
                  <el-checkbox :model-value="c.included" :disabled="busy||store.plan.archived||!store.plan.can_manage_plan" @change="toggleFeeding(c)">{{ c.location }}</el-checkbox>
                  <details><summary>识别依据（{{ c.evidence.length }}）</summary><p v-for="e in c.evidence" :key="e">{{ e }}</p></details>
                </div>
                <p v-if="!planBuilding.feeding.length" class="section-empty">未识别到当前高脂喂养笼位。</p>
              </section>
            </el-tab-pane>
            <el-tab-pane label="Markdown 正文" name="markdown" lazy>
              <div class="md-toolbar">
                <el-radio-group v-model="mdMode" size="small"><el-radio-button value="preview">预览</el-radio-button><el-radio-button value="source">源码</el-radio-button></el-radio-group>
                <el-button size="small" :disabled="busy" @click="copyMd">复制</el-button>
              </div>
              <!-- renderMarkdownLite escapes all text before adding tags -->
              <div v-if="mdMode==='preview'" class="md-render" v-html="mdHtml"></div>
              <pre v-else class="md-preview">{{ planBuilding.markdown }}</pre>
            </el-tab-pane>
          </el-tabs>

          <footer v-if="store.plan.can_manage_plan" class="plan-footer">
            <el-button v-if="!store.plan.archived" :disabled="busy" @click="archive">归档此清单</el-button>
            <el-button type="danger" plain :disabled="busy" @click="deletePlan">删除此清单</el-button>
          </footer>
          <p v-if="savedPath" class="muted saved-path">已保存：data/{{ savedPath }}</p>
        </template>
        <el-empty v-else-if="viewScope==='mine'" description="当天没有你的品系清单，可新建后加入项目。" :image-size="75" />
      </div>
      </div>
    </Transition>
  </aside>
  <CompleteItemDialog v-if="store.plan" v-model="completeOpen" :plan="store.plan" :item="completeItem" @saved="p=>store.plan=p" />
  <el-dialog v-model="carryover.open" title="复制以前未完成项" width="min(660px, 96vw)" :close-on-click-modal="!carryover.saving" :close-on-press-escape="!carryover.saving" :show-close="!carryover.saving">
    <p class="carryover-target">添加到 {{ carryover.plan?.scheduled_on }} 的清单 · {{ carryover.plan?.strains.join('、') }}</p>
    <el-alert v-if="carryover.error" :title="carryover.error" type="error" :closable="false" show-icon />
    <div class="carryover-list" v-loading="carryover.loading">
      <el-empty v-if="!carryover.loading&&!carryover.error&&!carryover.groups.length" description="以前的清单中没有可复制的未完成项目" :image-size="52" />
      <el-checkbox-group v-else v-model="carryover.keys" aria-label="选择以前未完成项目" :disabled="carryover.saving">
        <section v-for="group in carryover.groups" :key="group.id">
          <h4>{{ group.scheduled_on }} · 清单 #{{ group.id }}</h4>
          <el-checkbox v-for="item in group.items" :key="item.key" :value="item.key" class="carryover-choice">
            <strong>{{ item.action }}</strong>
            <small>{{ item.strain }} · {{ item.location }}</small>
            <small v-if="item.reason">上次未完成原因：{{ item.reason }}</small>
          </el-checkbox>
        </section>
      </el-checkbox-group>
    </div>
    <template #footer>
      <el-button :disabled="carryover.saving" @click="carryover.open=false">取消</el-button>
      <el-button type="primary" :loading="carryover.saving" :disabled="carryover.loading||!carryover.keys.length||carryover.keys.length>300" @click="saveCarryover">{{ carryover.keys.length ? `添加 ${carryover.keys.length} 项到清单` : '添加到清单' }}</el-button>
    </template>
  </el-dialog>
  <el-dialog v-model="createOpen" title="新建每周处理清单" width="min(500px, 96vw)"><el-form label-position="top"><el-form-item label="处理日期"><el-date-picker v-model="createForm.scheduled_on" type="date" value-format="YYYY-MM-DD" :clearable="false" aria-label="处理日期" /></el-form-item><el-form-item label="本次负责品系"><el-select v-model="createForm.strains" multiple aria-label="清单品系"><el-option v-for="s in availableStrains" :key="s" :value="s" /></el-select></el-form-item><p class="muted">周二通常做大处理，周五通常做常规检查；任何日期都可按需加入剪尾等项目。</p></el-form><template #footer><el-button type="primary" :loading="busy" @click="create">创建清单</el-button></template></el-dialog>
  <el-dialog v-if="store.plan" v-model="itemOpen" :title="editingKey ? '修改待处理项目' : '加入待处理项目'" width="min(620px, 96vw)"><el-form label-position="top" :disabled="busy||boxSaving">
    <el-form-item label="处理类型">
      <el-radio-group v-model="formSection" :disabled="!!editingKey && !['cull','takeout'].includes(formSection)">
        <el-radio-button v-for="s in sections" :key="s.kind" :value="s.kind" :disabled="!!editingKey && s.kind!==formSection && !(form.kind==='cull' && ['cull','takeout'].includes(s.kind))">{{ s.label }}</el-radio-button>
      </el-radio-group>
    </el-form-item>
    <el-form-item :label="form.kind==='custom'?'来源笼位（选填）':'来源笼位'"><el-select v-model="form.cage_id" :clearable="form.kind==='custom'" :disabled="!!editingKey" filterable aria-label="来源笼位" @change="changeCage"><el-option v-for="c in planCages" :key="c.id" :value="c.id" :label="cageLocation(c)+' · '+cageType(c)" /></el-select></el-form-item>
    <p v-if="sourceCage" class="muted">加入 {{ buildingLabel(sourceCage.work_building_id) }}</p>
    <template v-else-if="form.kind==='custom'">
      <el-form-item v-if="store.plan.strains.length>1" label="归属品系"><el-select v-model="form.custom_strain" :disabled="!!editingKey" aria-label="归属品系" @change="changeCage"><el-option v-for="strain in store.plan.strains" :key="strain" :value="strain" /></el-select></el-form-item>
      <el-form-item label="处理楼栋"><el-radio-group v-model="form.custom_building" :disabled="!!editingKey" aria-label="处理楼栋"><el-radio-button v-for="building in store.plan.buildings" :key="building.id" :value="building.id">{{ building.label }}</el-radio-button></el-radio-group></el-form-item>
    </template>
    <el-form-item v-if="form.kind!=='custom'||sourceCage" :label="form.kind==='tail'?'剪尾对象':'处理对象'"><el-radio-group v-model="tailMode" :disabled="!!editingKey" @change="form.litter_id=null;form.mouse_ids=[];form.gender='未知'"><el-radio-button value="mice">已编号小鼠</el-radio-button><el-radio-button value="litter" :disabled="!cageLitters.length">未编号整窝{{ cageLitters.length?`（${cageLitters.length}）`:'' }}</el-radio-button></el-radio-group></el-form-item>
    <template v-if="tailMode==='litter'">
      <el-form-item label="新生批次"><el-select v-model="form.litter_id" :disabled="!!editingKey" aria-label="新生批次" @change="form.gender='未知'"><el-option v-for="l in cageLitters" :key="l.id" :value="l.id" :disabled="form.kind==='tail'&&(l.tail_excluded||l.dob>store.plan.scheduled_on)" :label="litterLabel(l)" /></el-select></el-form-item>
      <template v-if="form.kind==='tail'">
        <el-form-item label="耳标编号方式（必选）" required>
          <el-radio-group v-model="earTagMode" @change="onEarTagModeChange">
            <el-radio-button value="prefix">指定品系耳标字母前缀</el-radio-button>
            <el-radio-button value="onsite">按现场实际耳标确认</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <template v-if="earTagMode==='prefix'">
          <div class="prefix-row">
            <el-form-item label="品系耳标字母前缀（必填，区分大小写）" required style="flex:1">
              <el-autocomplete v-model="form.prefix" :fetch-suggestions="prefixSuggestions" :highlight-first-item="false" :select-when-unmatched="true" clearable aria-label="耳标前缀" placeholder="请选择或输入字母前缀，如 D / F / f / I" />
            </el-form-item>
            <el-form-item label="自定义起始号（可选）" style="width:170px">
              <el-input-number v-model="form.start_number" aria-label="自定义耳标起始号" :min="1" :max="1000000" :controls="false" :disabled="!form.prefix" placeholder="自动续号" style="width:100%" />
            </el-form-item>
          </div>
          <div v-if="prefixes.length" class="prefix-presets">
            <span class="muted">本品系常用前缀：</span>
            <button v-for="px in prefixes" :key="px" type="button" :disabled="busy||boxSaving" class="prefix-pill" :class="{active: form.prefix===px}" @click="form.prefix=px">{{ px }}</button>
          </div>
          <EarBoxPicker v-if="boxState && tagQuery" :prefix="tagQuery.prefix" :state="boxState"
            :start="firstTagNumber" v-model:second="secondBox" :busy="busy || boxSaving" :saving="boxSaving"
            @assign="assignEarBox" />
          <div class="tag-preview" role="status" :class="{'is-conflict':tagPreview?.conflict,'is-warning':tagPreview?.warning||tagPreview?.error}">
            <strong>{{ tagHint }}</strong>
            <span v-if="tagPreview?.warning && !tagPreview?.conflict">{{ tagPreview.warning }}</span>
          </div>
          <p class="muted">{{ editingKey?'同前缀留空保留原建议。':'留空优先按当前盒或本房间续号。' }}手填起点和第二盒仅用于本窝。</p>
        </template>
        <p v-else class="muted">清单将写明「按现场实际耳标登记」，不提前预留号段，剪尾完成后再按现场实际耳标录入档案。</p>
      </template>
      <p v-else class="muted">按整窝当前未编号数量处理，适用于日龄偏大、不适合剪尾的幼鼠；分笼和淘汰可只选雄性或雌性。</p>
    </template>
    <el-form-item v-if="tailMode==='mice'" :label="form.kind==='custom'?'小鼠（选填）':form.kind==='feedback'?'小鼠（不选则反馈整笼）':'选择小鼠'"><el-select v-model="form.mouse_ids" multiple filterable aria-label="处理小鼠" :remote="form.kind==='custom'&&!sourceCage" :remote-method="searchCustomMice" :placeholder="form.kind==='custom'&&!sourceCage?'可按鼠号搜索':''"><el-option v-for="m in cageMice" :key="m.id" :value="m.id" :disabled="form.kind==='tail'&&!m.tail_can_plan&&!form.mouse_ids.includes(m.id)" :label="mouseOptionLabel(m)" /></el-select></el-form-item>
    <p v-if="form.kind==='tail'" class="muted">可手动安排提前剪尾。达到 {{ candidates.tail_age_days }} 天时才出现在自动待剪尾提醒中。</p>
    <template v-if="form.kind==='split'"><el-form-item label="目标笼位"><el-select v-model="form.target_cage_id" filterable aria-label="目标笼位"><el-option v-for="c in targetCages" :key="c.id" :value="c.id" :disabled="reservedByOther(c)" :label="(createdCages.has(c.id)?'新增 · ':'')+cageLocation(c)+' · '+cageType(c)+(c.reserved?' · 已预留':'')" /></el-select><el-button class="new-cage-button" @click="newCage">新增目标笼</el-button></el-form-item></template>
    <el-form-item v-if="['split','cull'].includes(form.kind)" :label="tailMode==='litter'?'处理哪些幼鼠':'需现场确认的性别'"><el-radio-group v-model="form.gender"><el-radio-button value="M">{{ tailMode==='litter'?'只处理雄性':'雄' }}</el-radio-button><el-radio-button value="F">{{ tailMode==='litter'?'只处理雌性':'雌' }}</el-radio-button><el-radio-button value="未知">{{ tailMode==='litter'?'整窝 / 现场确认':'待现场确认' }}</el-radio-button></el-radio-group></el-form-item>
    <el-form-item v-if="form.kind==='feedback'" label="反馈内容"><el-select v-model="feedbackPreset" @change="form.text=feedbackPreset"><el-option v-for="t in ['小鼠数量','小鼠状况','小鼠数量和状况','自定义']" :key="t" :value="t" /></el-select></el-form-item>
    <el-form-item :label="form.kind==='custom'?'自定义处理内容（选填）':form.kind==='feedback'?'反馈说明':'补充说明 / 备注'"><el-input v-model="form.text" type="textarea" :rows="3" maxlength="2000" aria-label="处理说明" /></el-form-item>
    <el-alert v-if="form.kind==='custom'" type="info" :closable="false" show-icon title="自定义任务只记录清单执行结果。如需修改小鼠状态、笼位或其他档案内容，请在小鼠列表中手动登记。" />
  </el-form><template #footer><el-button @click="itemOpen=false">取消</el-button><el-button type="primary" :loading="busy" :disabled="boxSaving" @click="saveItem">{{ editingKey ? '保存修改' : '加入清单' }}</el-button></template></el-dialog>
  <el-dialog v-model="cageOpen" title="新增分笼目标" width="min(480px, 96vw)">
    <el-form label-position="top">
      <el-form-item label="房间"><el-select v-model="newCageForm.room" @change="changeNewRoom"><el-option v-for="room in housing.rooms" :key="room" :value="room" /></el-select></el-form-item>
      <el-form-item v-if="reusableCages.length" label="可复用笼号"><el-select v-model="newCageForm.reuse_cage_id" clearable filterable aria-label="可复用笼号" @change="selectReusable"><el-option v-for="c in reusableCages" :key="c.id" :value="c.id" :label="c.cage_code" /></el-select></el-form-item>
      <el-form-item label="笼号"><el-input v-model="newCageForm.cage_code" :disabled="!!newCageForm.reuse_cage_id" aria-label="新笼号" /></el-form-item>
      <el-form-item label="笼架"><el-select v-model="newCageForm.rack_id" clearable aria-label="新笼架"><el-option v-for="r in housing.racks.filter(r=>r.room===newCageForm.room&&r.rows)" :key="r.id" :value="r.id" :label="r.name" /></el-select></el-form-item>
      <el-form-item label="实际坐标（可留空）"><el-input v-model="newCoordinate" :disabled="!newCageForm.rack_id" placeholder="例如 9A；不确定可留空" aria-label="新笼坐标" clearable /></el-form-item>
      <p class="muted">新笼属于来源品系。坐标留空时在该房间的「待分配位置」显示。登记实际分笼后，小鼠才转入目标笼。</p>
    </el-form>
    <template #footer><el-button type="primary" :loading="busy" @click="saveNewCage">创建目标笼</el-button></template>
  </el-dialog>
  <el-dialog v-model="statusOpen" :title="statusForm.kind==='email'?'登记邮件发送状态':'登记小鼠处理状态'" width="min(520px, 96vw)"><el-form label-position="top"><el-form-item label="实际状态"><el-radio-group v-model="statusForm.confirmed"><el-radio-button :value="true">{{ statusForm.kind==='email'?'邮件已发送':'小鼠处理已完成' }}</el-radio-button><el-radio-button :value="false">更正为未完成</el-radio-button></el-radio-group></el-form-item><el-form-item v-if="statusForm.confirmed" label="实际发生时间（北京时间）"><el-date-picker v-model="statusForm.recorded_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" aria-label="实际发生时间" :clearable="false" /></el-form-item><el-form-item :label="statusForm.kind==='processing'?'实际处理反馈 / 更正原因（必填）':'发送说明 / 更正原因（必填）'"><el-input v-model="statusForm.note" type="textarea" :rows="4" maxlength="3000" aria-label="状态反馈" /></el-form-item><p class="muted">{{ statusForm.kind==='email'?'请在实际发送邮件后登记；本系统不会代发邮件。':'请根据实际处理反馈登记。逐项“登记结果”全部完成后会自动标记为已完成。' }}</p></el-form><template #footer><el-button @click="statusOpen=false">取消</el-button><el-button type="primary" :loading="busy" @click="saveStatus">保存状态记录</el-button></template></el-dialog>
</template>

<script setup>
import {ref,reactive,computed,onMounted,onBeforeUnmount,watch,nextTick,toRaw} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import api,{qiwulabApi,dutyApi} from '@/api'
import {useAuthStore} from '@/stores/auth'
import {useWorkPlanStore} from '@/stores/workPlan'
import {renderMarkdownLite,copyRich} from '@/utils/markdownLite'
import {workSections,workSection} from '@/utils/workSections'
import {earPrefixOptions} from '@/utils/earTags'
import {cageTypeLabel} from '@/utils/cageDisplay'
import EarBoxPicker from '@/components/EarBoxPicker.vue'
import CompleteItemDialog from '@/components/CompleteItemDialog.vue'
const completeOpen=ref(false),completeItem=ref(null)
function openComplete(item){completeItem.value=item;completeOpen.value=true}
const auth=useAuthStore(),store=useWorkPlanStore(),plans=ref([]),selectedId=ref(null),loading=ref(false),busy=ref(false),tab=ref('items'),savedPath=ref('')
const calendarDate=ref(new Date(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date())+'T12:00:00')),calendarCounts=ref({}),daySummary=ref(null),viewScope=ref(auth.canManageLab?'mine':'all')
const dateText=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`
const selectedDay=computed(()=>dateText(calendarDate.value)),dayPlans=computed(()=>plans.value.filter(p=>p.scheduled_on===selectedDay.value))
const planBuilding=computed(()=>store.plan?.buildings.find(b=>b.id===store.buildingId))
const shownDay=computed(()=>daySummary.value?.on_date===selectedDay.value?daySummary.value.buildings.find(b=>b.id===store.buildingId):null)
const dailyMarkdown=computed(()=>renderMarkdownLite(shownDay.value?.markdown))
const buildingLabel=id=>store.plan?.buildings.find(b=>b.id===id)?.label
let dayRequest=0,session=0
const pendingReads=new Map()
function readOnce(key,load){
  if(!pendingReads.has(key)){
    const request=load().finally(()=>{if(pendingReads.get(key)===request)pendingReads.delete(key)})
    pendingReads.set(key,request)
  }
  return pendingReads.get(key)
}
const readDay=date=>readOnce('day:'+date,()=>dutyApi.day(date))
async function loadCalendar(){const d=calendarDate.value;return api.get('/qiwulab/work-calendar',{params:{start:dateText(new Date(d.getFullYear(),d.getMonth(),1)),end:dateText(new Date(d.getFullYear(),d.getMonth()+1,0)),scope:viewScope.value}})}
async function changeDay(){
  const request=++dayRequest, date=selectedDay.value, scope=viewScope.value
  try{
    const calendar=readOnce('calendar:'+scope+date.slice(0,7),loadCalendar)
    if(scope==='mine'){
      if(!dayPlans.value.some(p=>p.id===selectedId.value))selectedId.value=dayPlans.value[0]?.id||null
      if(!selectedId.value)store.plan=null
    }
    const [counts,detail]=await Promise.all([calendar,scope==='all'?readDay(date):selectedId.value?loadPlan():null])
    if(request!==dayRequest||date!==selectedDay.value||scope!==viewScope.value)return false
    if(!samePayload(calendarCounts.value,counts))calendarCounts.value=counts
    if(scope==='all'&&!samePayload(daySummary.value,detail))daySummary.value=detail
    return scope==='all'||!selectedId.value||!!detail
  }catch(e){if(request===dayRequest)failure(e);return false}
}
function selectDay(day){calendarDate.value=new Date(day+'T12:00:00')}
watch([selectedDay,viewScope],()=>{if(store.open&&!pendingReads.has('plans'))changeDay()})
async function copyDay(){const date=selectedDay.value,id=store.buildingId;try{const summary=await readDay(date);if(date!==selectedDay.value||id!==store.buildingId)return;daySummary.value=summary;await copyRich(summary.buildings.find(b=>b.id===id).markdown);ElMessage.success('已复制本楼当天汇总')}catch(e){failure(e)}}
async function downloadDay(){
  const date=selectedDay.value,id=store.buildingId
  try{
    const summary=await readDay(date)
    if(date!==selectedDay.value||id!==store.buildingId||viewScope.value!=='all')return
    daySummary.value=summary
  }catch(e){failure(e);return}
  const url=URL.createObjectURL(new Blob([shownDay.value.markdown],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=`work-day-${selectedDay.value}-${shownDay.value.id}.md`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
const options=reactive({strains:[],my_strains:[]}),housing=reactive({cages:[],racks:[],rooms:['饲养区','观察区'],available_cages:[]}),candidates=reactive({litters:[],prefixes:{},tail_age_days:21})
const availableStrains=computed(()=>auth.isAdmin?options.strains:options.my_strains)
const sections=workSections
const KIND_COLORS={takeout:['#b45309','#ffedd5'],tail:['#2563eb','#eff6ff'],split:['#7c3aed','#f5f3ff'],feedback:['#0d9488','#f0fdfa'],cull:['#dc2626','#fef2f2'],custom:['#475569','#f1f5f9']}
const kindStyle=kind=>({'--accent':KIND_COLORS[kind][0],'--accent-bg':KIND_COLORS[kind][1]})
const weekday=computed(()=>store.plan?'周'+'日一二三四五六'[new Date(store.plan.scheduled_on+'T00:00:00Z').getUTCDay()]:'')
const statusOf=kind=>store.plan?.status_data?.[kind]
// "饲养区 · A 架 · 8B · 001-1" → area / coordinate / cage, so the coordinate stands out.
function loc(text=''){const parts=text.split(' · ');const cage=parts.pop()||'';const coord=parts.pop()||'';return {area:parts.join(' · '),coord,cage,pending:coord.includes('待补')}}
const sectionRefs={},mdMode=ref('preview'),mdHtml=computed(()=>renderMarkdownLite(planBuilding.value?.markdown))
function jumpTo(kind){
  tab.value='items'
  const behavior=window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'
  requestAnimationFrame(()=>{if(store.open)sectionRefs[kind]?.scrollIntoView({behavior,block:'start'})})
}
const statusKinds=[{kind:'email',label:'邮件发送',pending:'未登记发送',done:'邮件已发送'},{kind:'processing',label:'小鼠处理',pending:'待处理 / 未登记完成',done:'小鼠处理已完成'}]
const statusOpen=ref(false),statusForm=reactive({kind:'email',confirmed:true,recorded_at:'',note:''})
let statusPlan=null
function openStatus(kind){statusPlan=store.plan;const parts=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(new Date()).replace(' ','T');Object.assign(statusForm,{kind,confirmed:true,recorded_at:parts,note:''});statusOpen.value=true}
function samePlan(plan){return !!plan&&store.plan?.id===plan.id&&store.plan?.version===plan.version}
async function saveStatus(){
  if(busy.value)return
  if(!samePlan(statusPlan))return ElMessage.warning('清单已更新，请关闭后重新核对')
  const plan=statusPlan
  busy.value=true
  try{
    const saved=await qiwulabApi.workStatus(plan.id,{version:plan.version,kind:statusForm.kind,
      recorded_at:statusForm.confirmed?statusForm.recorded_at:null,note:statusForm.note})
    if(samePlan(plan))store.plan=saved
    statusOpen.value=false;ElMessage.success('状态和反馈已记录')
  }catch(e){failure(e);await loadPlan()}finally{busy.value=false}
}
// Count and render the same groups. A dock toggle should never rescan the plan for each section.
const itemsBySection=computed(()=>{
  const building=planBuilding.value, groups=new Map()
  if(!building)return groups
  const byKey=new Map(building.items.map(item=>[item.key,item]))
  for(const group of building.display_groups){
    const kind=workSection(group)
    if(!groups.has(kind))groups.set(kind,[])
    groups.get(kind).push({...group,place:loc(group.location),members:group.member_keys.map(key=>byKey.get(key)).filter(Boolean)})
  }
  return groups
})
const itemsFor=kind=>itemsBySection.value.get(kind)||[]
const mountedGroups=reactive(new Set())
function showMembers(event,key){
  if(event.target===event.currentTarget&&event.target.open)mountedGroups.add(key)
}
watch([()=>store.plan?.id,()=>store.buildingId,viewScope],()=>mountedGroups.clear())
function failure(e){ElMessage.error(e.response?.data?.detail||e.message||'操作失败')}
function notify(){window.dispatchEvent(new CustomEvent('work-plan-updated',{detail:{source:'work-planner'}}))}
const carryover=reactive({open:false,plan:null,loading:false,saving:false,groups:[],keys:[],error:''})
let carryoverRequest=0
async function openCarryover(){
  const plan=store.plan, request=++carryoverRequest
  Object.assign(carryover,{open:true,plan,loading:true,groups:[],keys:[],error:''})
  try{
    const groups=await qiwulabApi.workCarryover(plan.id)
    if(request===carryoverRequest)carryover.groups=groups
  }catch(e){if(request===carryoverRequest)carryover.error=e.response?.data?.detail||'旧清单加载失败'}
  finally{if(request===carryoverRequest)carryover.loading=false}
}
async function saveCarryover(){
  const plan=store.plan, keys=[...carryover.keys]
  if(!keys.length||carryover.saving)return
  if(!samePlan(carryover.plan)){carryover.error='清单已更新，请关闭后重新核对';return}
  carryover.saving=true;carryover.error=''
  try{
    const saved=await qiwulabApi.copyWorkCarryover(plan.id,{version:plan.version,item_keys:keys})
    if(store.plan?.id===plan.id){
      store.plan=saved;tab.value='items';savedPath.value=''
      const copied=saved.items.slice(-keys.length)
      if(copied.length&&!copied.some(item=>item.building_id===store.buildingId))store.buildingId=copied[0].building_id
    }
    carryover.open=false
    notify()
    ElMessage.success(`已添加 ${keys.length} 项到 ${saved.scheduled_on} 的清单`)
  }catch(e){
    carryover.error=e.response?.data?.detail||'未完成项目复制失败'
    if(e.response?.status===409&&selectedId.value===plan.id)await loadPlan()
  }finally{carryover.saving=false}
}
function nextDay(tuesday=false,from=''){const text=from||new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date());const d=new Date(text+'T00:00:00Z');while(!(tuesday?d.getUTCDay()===2:[2,5].includes(d.getUTCDay())))d.setUTCDate(d.getUTCDate()+1);return d.toISOString().slice(0,10)}
async function init(){
  const current=session
  const rows=await readOnce('plans',()=>qiwulabApi.workPlans())
  if(current===session)plans.value=rows
}
const openButton=ref(null),closeButton=ref(null)
const panelMounted=ref(store.open),loadFailed=ref(false)
let refreshTicket=0
function openFromTab(){
  openPanel()
  nextTick(()=>{if(store.open)closeButton.value?.$el?.focus({preventScroll:true})})
}
function closePanel(){
  store.open=false
  nextTick(()=>{if(!store.open)openButton.value?.focus({preventScroll:true})})
}
function openPanel(){store.open=true;return refresh()}
async function refresh(){
  if(!store.open)return false
  const ticket=++refreshTicket
  loading.value=true
  loadFailed.value=false
  let ready=false
  try{
    if(auth.canManageLab)await init()
    if(ticket!==refreshTicket)return false
    ready=await changeDay()
    return ready&&ticket===refreshTicket&&store.open
  }catch(e){if(ticket===refreshTicket)failure(e);return false}
  finally{
    if(ticket===refreshTicket){
      loading.value=false
      loadFailed.value=!ready
    }
  }
}
// A version alone cannot capture changed permissions, computed warnings or current cage labels.
function samePayload(current,incoming){
  return current===incoming||JSON.stringify(toRaw(current))===JSON.stringify(incoming)
}
let planRequest=0
async function loadPlan(){
  const id=selectedId.value,request=++planRequest
  if(store.plan?.id!==id)store.plan=null
  try{
    if(!id)return
    const plan=await readOnce('plan:'+id,()=>qiwulabApi.workPlan(id))
    if(request!==planRequest||selectedId.value!==id||plan.scheduled_on!==selectedDay.value)return
    if(store.plan?.id===id&&store.plan.version>plan.version)return store.plan
    if(!samePayload(store.plan,plan)){
      store.plan=plan
      savedPath.value=''
    }
    return plan
  }catch(e){if(request===planRequest)failure(e)}
}
const createOpen=ref(false),createForm=reactive({scheduled_on:nextDay(),strains:[]});let pending=null
async function newPlan(){
  const current=session
  try{
    const data=await readOnce('options',()=>qiwulabApi.options())
    if(current!==session)return
    Object.assign(options,data)
  }catch(e){if(current===session)failure(e);return}
  createForm.strains=[...availableStrains.value];createForm.scheduled_on=pending?nextDay(pending.kind==='tail'):selectedDay.value;createOpen.value=true}
async function create(){busy.value=true;try{store.plan=await qiwulabApi.createWorkPlan(createForm);selectedId.value=store.plan.id;createOpen.value=false;viewScope.value='mine';calendarDate.value=new Date(createForm.scheduled_on+'T12:00:00');await refresh();if(pending){const context=pending;pending=null;await beginItem(context)}}catch(e){failure(e)}finally{busy.value=false}}
const itemOpen=ref(false),editingKey=ref(null),tailMode=ref('litter'),earTagMode=ref('prefix'),feedbackPreset=ref('小鼠数量和状况'),cageMice=ref([])
function onEarTagModeChange(mode){
  if(mode==='onsite'){form.prefix='';form.start_number=null}
  else if(!form.prefix&&prefixes.value.length===1){form.prefix=prefixes.value[0]}
}
const empty=()=>({kind:'feedback',cage_id:null,litter_id:null,mouse_ids:[],prefix:'',start_number:null,target_cage_id:null,gender:'未知',cull_mode:'淘汰',text:'',custom_strain:null,custom_building:'housing'})
const form=reactive(empty()),planCages=computed(()=>housing.cages.filter(c=>store.plan?.strains.includes(c.strain)))
const formSection=computed({
  get:()=>workSection(form),
  set:section=>{
    const kind=section==='takeout'?'cull':section
    const changed=kind!==form.kind
    form.kind=kind
    form.cull_mode=section==='takeout'?'带出':'淘汰'
    if(changed&&!editingKey.value)changeKind()
  },
})
const secondBox=ref(null),boxState=ref(null),suggestedStart=ref(null),boxSaving=ref(false),boxRevision=ref(0)
const tagContext=computed(()=>{
  if(!itemOpen.value||form.kind!=='tail'||tailMode.value!=='litter'||earTagMode.value!=='prefix')return null
  const prefix=(form.prefix||'').trim()
  if(!form.cage_id||!form.litter_id||!/^[A-Za-z]{1,8}$/.test(prefix))return null
  return {prefix,cage_id:form.cage_id,litter_id:form.litter_id,item_key:editingKey.value||undefined}
})
function clearBoxState(){
  boxState.value=null
  secondBox.value=null
  suggestedStart.value=null
}
watch(tagContext,clearBoxState)
const firstTagNumber=computed(()=>form.start_number??suggestedStart.value)
watch(firstTagNumber,n=>{
  if(secondBox.value && n>=secondBox.value && n<secondBox.value+100)secondBox.value=null
})
const tagQuery=computed(()=>tagContext.value && {
  ...tagContext.value,start_number:form.start_number??undefined,second_box_first:secondBox.value??undefined,
})
const tagPreview=ref(null)
watch([tagQuery,boxRevision],([params,revision],_,onCleanup)=>{
  tagPreview.value=null
  if(!params)return
  const controller=new AbortController()
  const current=()=>!controller.signal.aborted && tagQuery.value===params && revision===boxRevision.value
  const timer=setTimeout(async()=>{
    try{
      const response=await api.get('/qiwulab/ear-tags/next',{params,signal:controller.signal})
      if(!current())return
      tagPreview.value=response
      boxState.value=response.box_state??null
      if(!params.start_number)suggestedStart.value=response.next_number??null
      if(secondBox.value && !boxState.value?.boxes.some(box=>box.first===secondBox.value && box.room===boxState.value.room)){
        secondBox.value=null
        ElMessage.warning('第二盒的归属已变更，请重新核对')
      }
    }catch(e){
      if(!current())return
      const detail=e.response?.data?.detail
      tagPreview.value={error:typeof detail==='string'?detail:'暂时无法预览，保存时会再次核对'}
    }
  },180)
  onCleanup(()=>{clearTimeout(timer);controller.abort()})
})
async function assignEarBox(first){
  const context=tagContext.value,state=boxState.value
  if(!context||!state||busy.value||boxSaving.value)return
  const {prefix,cage_id}=context
  const previous=state.boxes.find(box=>box.first===first)
  const transfer=!!previous && previous.room!==state.room
  const label=`${prefix}${first}–${prefix}${first+99}`
  boxSaving.value=true
  try{
    if(transfer){
      try{
        await ElMessageBox.confirm(
          `将 ${label} 整盒从${previous.room}转到${state.room}？剩余号码随盒转移。历史记录和已有清单保持原样，后续推荐会避开已用号和清单建议号。`,
          '确认转移耳标盒',{type:'warning',confirmButtonText:'确认转移',cancelButtonText:'取消'},
        )
      }catch{return}
    }
    if(tagContext.value!==context)return
    if(boxState.value?.version!==state.version||boxState.value.room!==state.room)return ElMessage.warning('耳标盒已变更，请重新选择')
    await api.put('/qiwulab/ear-tags/box',{prefix,cage_id,first,version:state.version,transfer})
    if(tagContext.value===context){
      form.start_number=null
      clearBoxState()
      boxRevision.value++
    }
    ElMessage.success(`${state.room} 当前盒已设为 ${label}`)
  }catch(e){
    if(tagContext.value===context && e.response?.status===409){
      clearBoxState()
      boxRevision.value++
    }
    failure(e)
  }finally{boxSaving.value=false}
}
const tagHint=computed(()=>{
  if(!form.litter_id)return '选择新生批次后可查看建议号段'
  if(!tagQuery.value)return form.prefix?'请输入 1–8 位英文字母':'选择或输入耳标前缀'
  const result=tagPreview.value
  if(!result)return '正在核对耳标…'
  if(result.error||result.conflict)return result.error||result.conflict
  if(!result.next)return result.after_cage?`待 ${result.after_date||''} ${result.after_cage} 确认后续号`:'等待前一笼确认后续号'
  const range=result.range_label||(result.last&&result.last!==result.next?`${result.next} – ${result.last}`:result.next)
  const hint=form.start_number?'本窝选用':'本窝建议'
  return `${hint} ${range}${result.last?'':'（数量待确认，仅核对起始号）'}`
})
function cageType(c){return cageTypeLabel(c)}
watch([()=>form.mouse_ids,cageMice],([ids])=>{
  if(tailMode.value!=='mice'||editingKey.value||!['cull','split'].includes(form.kind))return
  const mice=cageMice.value.filter(m=>ids.includes(m.id))
  if(mice.length!==ids.length)return
  const genders=[...new Set(mice.map(m=>m.gender))]
  form.gender=genders.length===1&&['M','F'].includes(genders[0])?genders[0]:'未知'
},{deep:true})
const sourceCage=computed(()=>housing.cages.find(c=>c.id===form.cage_id)),targetCages=computed(()=>planCages.value.filter(c=>c.strain===sourceCage.value?.strain&&c.id!==form.cage_id))
function reservedByOther(c){return c.use_state==='waiting'&&(c.reserved_for_transfer||c.reservation_plan_ids?.some(id=>id!==store.plan?.id))}
const cageLitters=computed(()=>candidates.litters.filter(l=>l.cage_id===form.cage_id)),prefixes=computed(()=>candidates.prefixes[sourceCage.value?.strain]||[])
function prefixSuggestions(query,callback){callback(earPrefixOptions(prefixes.value,query).map(value=>({value})))}
function cageLocation(c){const r=housing.racks.find(r=>r.id===c.rack_id);const room=c.work_building_id==='observation'?'观察区':c.room;return r&&r.room===room&&c.position!==null?`${r.room} · ${r.name} · ${r.rows-Math.floor(c.position/r.columns)}${String.fromCharCode(65+c.position%r.columns)} · ${c.cage_code}`:`${room} · 位置待补 · ${c.cage_code}`}
function genderName(g){return {M:'雄',F:'雌'}[g]||'未知'}
let editorRequest=0,editorPlan=null
async function prepareEditor(){
  const plan=store.plan,request=++editorRequest
  try{
    const [locations,found]=await Promise.all([
      readOnce('housing',()=>qiwulabApi.housing()),
      readOnce('candidates:'+plan.scheduled_on,()=>qiwulabApi.workCandidates({scheduled_on:plan.scheduled_on,include_excluded:true})),
    ])
    if(request!==editorRequest||!samePlan(plan))return false
    editorPlan={id:plan.id,version:plan.version}
    Object.assign(housing,locations)
    Object.assign(candidates,found)
    return true
  }catch(e){if(request===editorRequest)failure(e);return false}
}
async function beginItem(context={}){
  editingKey.value=null
  viewScope.value='mine'
  if(store.plan?.status_data?.processing?.at){ElMessage.warning('清单已登记处理完成；需要修改时请先更正完成状态');return}
  if(!store.plan||store.plan.archived){pending=context;await newPlan();return}
  if(!await prepareEditor())return
  Object.assign(form,empty());for(const key of Object.keys(empty()))if(context[key]!==undefined)form[key]=context[key]
  if(context.kind==='takeout'){form.kind='cull';form.cull_mode='带出'}
  if(form.kind==='custom'&&!form.custom_strain)form.custom_strain=store.plan.strains[0]||null
  if(form.cage_id&&!planCages.value.some(c=>c.id===form.cage_id)){ElMessage.warning('此笼位不在当前清单品系中，请新建对应品系清单');return}
  tailMode.value=context.litter_id?'litter':context.mouse_ids?.length?'mice':defaultMode(form.kind)
  earTagMode.value='prefix'
  if(form.kind==='tail'&&tailMode.value==='litter'&&!form.prefix&&prefixes.value.length===1)form.prefix=prefixes.value[0]
  itemOpen.value=true
  if(form.cage_id)await fetchCageMice()
  if(form.kind==='feedback'&&!form.text)form.text=feedbackPreset.value
}
async function editItem(member){
  if(!store.plan||store.plan.archived||store.plan.execution_closed)return
  if(!await prepareEditor())return
  editingKey.value=member.key
  Object.assign(form,empty(),{
    kind:member.kind,
    cage_id:member.cage_id??null,
    litter_id:member.litter_id??null,
    mouse_ids:[...(member.mouse_ids||[])],
    prefix:member.prefix||'',
    start_number:null,
    target_cage_id:member.target_cage_id??null,
    gender:member.gender||'未知',
    cull_mode:member.cull_mode||'淘汰',
    text:member.text||'',
    custom_strain:member.strain||null,
    custom_building:member.building_id||'housing',
  })
  tailMode.value=member.litter_id?'litter':'mice'
  earTagMode.value=member.prefix?'prefix':'onsite'
  itemOpen.value=true
  if(form.cage_id)await fetchCageMice()
}
let cageRequest=0
async function fetchCageMice(){const id=++cageRequest;cageMice.value=[];if(!form.cage_id)return;const r=await qiwulabApi.mice({scope:'all',cage_id:form.cage_id,lifecycle:'alive',page_size:500});if(id===cageRequest)cageMice.value=r.items}
async function searchCustomMice(query){
  if(form.kind!=='custom'||form.cage_id||!query.trim())return
  const id=++cageRequest
  try{
    const result=await qiwulabApi.mice({scope:'all',strain:form.custom_strain,keyword:query.trim(),page_size:30})
    if(id===cageRequest){
      const selected=cageMice.value.filter(mouse=>form.mouse_ids.includes(mouse.id))
      cageMice.value=[...new Map([...selected,...result.items].map(mouse=>[mouse.id,mouse])).values()]
    }
  }catch(e){if(id===cageRequest)failure(e)}
}
async function changeCage(){form.gender='未知';form.mouse_ids=[];form.litter_id=null;form.target_cage_id=null;form.prefix='';form.start_number=null;if(tailMode.value==='litter'&&!cageLitters.value.length)tailMode.value='mice';if(form.kind==='tail'&&tailMode.value==='litter'&&earTagMode.value==='prefix'&&prefixes.value.length===1)form.prefix=prefixes.value[0];try{await fetchCageMice()}catch(e){failure(e)}}
function changeKind(){form.gender='未知';form.text=form.kind==='feedback'?feedbackPreset.value:'';form.litter_id=null;form.mouse_ids=[];form.target_cage_id=null;tailMode.value=defaultMode(form.kind);if(form.kind==='tail'&&tailMode.value==='litter'){earTagMode.value='prefix';if(!form.prefix&&prefixes.value.length===1)form.prefix=prefixes.value[0]}if(!form.cage_id){cageRequest++;cageMice.value=[]}if(form.kind==='custom'&&!form.custom_strain)form.custom_strain=store.plan.strains[0]||null}
// Tail clipping usually targets a litter; other kinds usually target numbered mice.
function defaultMode(kind){return kind==='tail'&&cageLitters.value.length?'litter':'mice'}
function litterLabel(l){return `${l.dob} · ${l.count??'若干'}只 · ${l.age_days}天 · ${l.tail_excluded?'不剪尾':l.due?'已达常规提醒日龄':'未达常规提醒日龄'}`}
function mouseOptionLabel(m){return `${m.mouse_code} · ${genderName(m.gender)}${form.kind==='tail'&&m.age_days!=null?` · ${m.age_days}天`:''}`}
const earConfirmations={
  ear_reservation_overlap:{flag:'allow_overlap',title:'耳标建议重合',confirm:'继续使用该号段'},
  ear_box_crossing:{flag:'allow_cross_box',title:'确认跨盒编号',confirm:'确认跨盒'},
}
async function submitWorkItem(plan,key,payload){
  const send=data=>key?qiwulabApi.updateWorkItem(plan.id,key,data):qiwulabApi.addWorkItem(plan.id,data)
  // Confirm each independent warning once. Any other conflict must be resolved by the user.
  while(true){
    try{
      return await send(payload)
    }catch(e){
      const detail=e.response?.data?.detail
      const prompt=earConfirmations[detail?.code]
      if(e.response?.status!==409||!prompt?.flag)throw e
      if(payload[prompt.flag])throw Error(detail.message)
      if(!itemOpen.value||editorPlan!==plan)return null
      try{
        await ElMessageBox.confirm(detail.message,prompt.title,{
          type:'warning',confirmButtonText:prompt.confirm,cancelButtonText:'返回改号',
        })
      }catch{return null}
      if(!itemOpen.value||editorPlan!==plan)return null
      if(!samePlan(plan)){
        ElMessage.warning('清单已更新，请重新打开项目核对')
        return null
      }
      payload={...payload,[prompt.flag]:true}
    }
  }
}
async function saveItem(){
  if(busy.value||boxSaving.value)return
  if(!editorPlan||store.plan?.id!==editorPlan.id||store.plan?.version!==editorPlan.version){
    itemOpen.value=false
    return ElMessage.warning('清单已更新，请重新打开项目核对')
  }
  if(form.kind==='tail'&&tailMode.value==='litter'){
    if(earTagMode.value==='prefix'){
      const cleaned=(form.prefix||'').trim()
      if(!/^[A-Za-z]{1,8}$/.test(cleaned)){
        ElMessage.warning('请选择品系耳标字母前缀（1–8位英文字母），或切换为「按现场实际耳标确认」')
        return
      }
      form.prefix=cleaned
    }else{
      form.prefix=''
      form.start_number=null
    }
  }
  busy.value=true
  const plan=editorPlan,key=editingKey.value
  try{
    let payload
    if(key){
      payload={version:plan.version,text:form.text,gender:form.gender}
      if(form.kind==='cull')payload.cull_mode=form.cull_mode
      if(tailMode.value==='mice')payload.mouse_ids=[...form.mouse_ids]
      if(form.kind==='split'){payload.target_cage_id=form.target_cage_id;payload.target_new=createdCages.has(form.target_cage_id)}
    }else{
      payload={...form,cage_id:form.cage_id||null,version:plan.version,target_new:form.kind==='split'&&createdCages.has(form.target_cage_id)}
      if(form.kind!=='cull')delete payload.cull_mode
      if(form.kind!=='custom'){delete payload.custom_strain;delete payload.custom_building}
      if(tailMode.value==='mice')payload.litter_id=null;else payload.mouse_ids=[]
    }
    const tailLitter=form.kind==='tail'&&tailMode.value==='litter'
    if(tailLitter && tagPreview.value?.ear_preview)payload.ear_preview=tagPreview.value.ear_preview
    if(tailLitter)payload.prefix=form.prefix
    else delete payload.prefix
    if(tailLitter&&form.start_number)payload.start_number=form.start_number
    else delete payload.start_number
    if(tailLitter&&form.prefix&&secondBox.value)payload.second_box_first=secondBox.value
    const updated=await submitWorkItem(plan,key,payload)
    if(!updated)return
    if(editorPlan===plan&&samePlan(plan)){
      store.plan=updated
      if(!key)store.buildingId=updated.items.at(-1).building_id
      editingKey.value=null;itemOpen.value=false;tab.value='items'
      ElMessage.success(key?'清单项目已更新':`已加入${planBuilding.value.label}`)
    }
    notify()
  }catch(e){
    failure(e)
    if(e.response?.status===409)boxRevision.value++
    await loadPlan()
  }finally{busy.value=false}
}
async function remove(item){
  const plan=store.plan
  try{
    await ElMessageBox.confirm('确认从当前清单删除此项目？（不会影响小鼠档案）','删除清单项目',{confirmButtonText:'确认删除',cancelButtonText:'取消',type:'warning'})
  }catch{return}
  if(!samePlan(plan))return ElMessage.warning('清单已更新，请重新核对')
  busy.value=true;try{const updated=await qiwulabApi.removeWorkItem(plan.id,item.key,plan.version);if(samePlan(plan))store.plan=updated;ElMessage.success('已删除项目');notify()}catch(e){failure(e);await loadPlan()}finally{busy.value=false}
}
async function quantity(id){try{const data=await qiwulabApi.workCandidates();const litter=data.litters.find(l=>l.id===id);if(!litter)throw Error('整窝已变化，请刷新');const {value}=await ElMessageBox.prompt('输入整窝实际总数量（包含已编号个体）','补实际数量',{inputPattern:/^([1-9]\d?|100)$/,inputErrorMessage:'请输入1～100',inputValue:litter.total_count?.toString()||''});await qiwulabApi.litterQuantity(id,{count:Number(value),expected_count:litter.total_count,expected_tagged_count:litter.tagged_count});await loadPlan();notify()}catch(e){if(!['cancel','close'].includes(e))failure(e)}}
async function toggleFeeding(c){busy.value=true;try{const excluded=store.plan.feeding.filter(f=>f.cage_id===c.cage_id?f.included:!f.included).map(f=>f.cage_id);store.plan=await qiwulabApi.workFeeding(store.plan.id,{version:store.plan.version,excluded})}catch(e){failure(e);await loadPlan()}finally{busy.value=false}}
async function exportMd(){busy.value=true;try{const data=await qiwulabApi.exportWorkPlan(store.plan.id,{version:store.plan.version,building_id:store.buildingId});savedPath.value=data.relative_path;const url=URL.createObjectURL(new Blob([data.markdown],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=data.filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);ElMessage.success('本楼 Markdown 已保存并导出')}catch(e){failure(e);await loadPlan()}finally{busy.value=false}}
async function copyMd(){const id=store.buildingId;try{const data=await loadPlan();if(!data||store.buildingId!==id)return;await copyRich(data.buildings.find(b=>b.id===id).markdown);ElMessage.success('已复制本楼正文')}catch{tab.value='markdown';ElMessage.info('请在 Markdown 正文中选择并复制')}}
watch(()=>store.buildingId,()=>{savedPath.value=''})
async function archive(){const plan=store.plan;try{await ElMessageBox.confirm('归档后清单不能再添加或移除项目；未登记的项目仍可在首页登记结果。','归档处理清单');if(!samePlan(plan))return ElMessage.warning('清单已更新，请重新核对');const saved=await qiwulabApi.archiveWorkPlan(plan.id,{version:plan.version});if(samePlan(plan))store.plan=saved;await init()}catch(e){if(!['cancel','close'].includes(e))failure(e)}}
async function deletePlan(){
  const target=store.plan;if(!target||busy.value)return
  try{
    await ElMessageBox.confirm(`删除 ${target.scheduled_on}（${target.strains.join('、')}）的整份清单？小鼠档案、已导出的 Markdown 和状态审计记录保留。未发送且未登记结果的草稿会自动释放建议号段。`,'删除待处理清单',{type:'warning',confirmButtonText:'确认删除',cancelButtonText:'取消'})
    busy.value=true;const result=await qiwulabApi.deleteWorkPlan(target.id,target.version)
    if(store.plan?.id===target.id){store.plan=null;selectedId.value=null;savedPath.value='';itemOpen.value=false;statusOpen.value=false;pending=null}
    await refresh();notify();ElMessage.success(result.released_ear_ranges?`清单已删除，已释放 ${result.released_ear_ranges} 个建议号段`:'清单已删除')
  }catch(e){if(!['cancel','close'].includes(e)){failure(e);await refresh()}}finally{busy.value=false}
}
// Cages created here are written as "新增笼位-【…】" in the instruction.
const createdCages=new Set()
const cageOpen=ref(false),newCoordinate=ref(''),newCageForm=reactive({cage_code:'',room:'饲养区',rack_id:null,reuse_cage_id:null})
const reusableCages=computed(()=>housing.available_cages.filter(c=>c.strain===sourceCage.value?.strain&&c.room===newCageForm.room))
function selectReusable(id){newCageForm.reuse_cage_id=id||null;newCageForm.cage_code=reusableCages.value.find(c=>c.id===id)?.cage_code||''}
function changeNewRoom(){if(newCageForm.reuse_cage_id)selectReusable(null);newCageForm.rack_id=null;newCoordinate.value=''}
function newCage(){if(!sourceCage.value)return ElMessage.warning('请先选择来源笼');const room=sourceCage.value.work_building_id==='observation'?'观察区':housing.rooms.includes(sourceCage.value.room)?sourceCage.value.room:'饲养区';Object.assign(newCageForm,{cage_code:'',room,rack_id:null,reuse_cage_id:null});newCoordinate.value='';cageOpen.value=true}
async function saveNewCage(){busy.value=true;try{const coordinate=newCoordinate.value.trim();const r=coordinate?housing.racks.find(r=>r.id===newCageForm.rack_id):null;let position=null;if(r){const m=newCoordinate.value.trim().toUpperCase().match(/^(\d{1,2})([A-T])$/);if(!m||Number(m[1])<1||Number(m[1])>r.rows||m[2].charCodeAt(0)-65>=r.columns)throw Error('请填写有效笼架坐标');position=(r.rows-Number(m[1]))*r.columns+m[2].charCodeAt(0)-65}const created=await qiwulabApi.cage(0,{...newCageForm,rack_id:r?.id||null,position,strain:sourceCage.value.strain,gender:form.gender,kind:'同性笼',treatment:''});Object.assign(housing,await qiwulabApi.housing());form.target_cage_id=created.id;createdCages.add(created.id);cageOpen.value=false;notify()}catch(e){failure(e)}finally{busy.value=false}}
async function acceptRequest(request){
  if(!request)return
  viewScope.value='mine'
  try{
    const ready=await openPanel()
    if(store.request!==request)return
    store.request=null
    if(ready)await beginItem(request)
  }catch(e){failure(e)}
}
watch(()=>store.request,acceptRequest)
watch(()=>store.plan?.id,(current,previous)=>{
  if(previous==null||current===previous)return
  editorRequest++;cageRequest++;carryoverRequest++
  itemOpen.value=cageOpen.value=completeOpen.value=statusOpen.value=carryover.open=false
  completeItem.value=null
})
let updateTimer
function invalidateReads(keepInFlight=false){
  clearTimeout(updateTimer)
  if(!keepInFlight)pendingReads.clear()
  session++;refreshTicket++;planRequest++;dayRequest++;editorRequest++;cageRequest++;carryoverRequest++
  loading.value=false
}
watch(()=>store.open,open=>{
  if(open){
    panelMounted.value=true
    return
  }
  // Reuse the calendar and cards but discard any callbacks from the previous opening.
  invalidateReads(true)
  store.request=null
  itemOpen.value=cageOpen.value=completeOpen.value=statusOpen.value=carryover.open=createOpen.value=false
  pending=null
},{flush:'sync'})
watch(()=>store.plan,()=>{if(!store.open)panelMounted.value=false})
watch([()=>auth.user?.username,()=>auth.user?.role],()=>{
  invalidateReads()
  store.reset()
  panelMounted.value=false
  loadFailed.value=false
  selectedId.value=null
  plans.value=[]
  daySummary.value=null
  calendarCounts.value={}
  viewScope.value=auth.canManageLab?'mine':'all'
  pending=null
  itemOpen.value=createOpen.value=false
})
function onExternalUpdated(event){
  if(event?.detail?.source==='work-planner')return
  pendingReads.clear()
  if(!store.open)return
  clearTimeout(updateTimer)
  updateTimer=setTimeout(()=>{
    if(!store.open)return
    refresh()
  },75)
}
onMounted(()=>{
  window.addEventListener('breeding-state-updated',onExternalUpdated)
  window.addEventListener('work-plan-updated',onExternalUpdated)
  if(store.request)acceptRequest(store.request)
  else if(store.open)refresh()
})
onBeforeUnmount(()=>{invalidateReads();window.removeEventListener('breeding-state-updated',onExternalUpdated);window.removeEventListener('work-plan-updated',onExternalUpdated)})
</script>

<style scoped>
.new-plan-large{width:100%;height:46px;font-size:16px;margin-bottom:12px}.scope-switch{margin-bottom:8px}.work-calendar :deep(.el-calendar__body){padding:6px}.work-calendar :deep(.el-calendar-day){height:44px;padding:0}.work-calendar :deep(.el-calendar__header){padding:8px 2px;flex-wrap:wrap;gap:5px}.calendar-cell{border:0;background:transparent;width:100%;height:100%;cursor:pointer;color:inherit;font:inherit}.calendar-cell small{display:block;color:#2563eb;font-size:10px}.daily-summary{padding:12px 0}.daily-summary .md-render{margin-top:12px}
.breeding-lines{background:#fff;border:1px dashed color-mix(in srgb,var(--accent) 45%,#fff);border-radius:8px;padding:8px 10px;margin-bottom:8px;font-size:12px}
.breeding-lines p{margin:0 0 4px;display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.breeding-lines b{color:var(--accent);margin-right:4px}
.breeding-cage{background:var(--accent-bg);border-radius:4px;padding:0 6px}
.breeding-lines small{color:#64748b}
.result-badge{display:inline-block;margin-left:6px;font-size:11px;padding:0 6px;border-radius:4px;background:#fef3c7;color:#92400e;vertical-align:1px}
.result-badge.done{background:#dcfce7;color:#166534}
.takeout-emphasis{color:#9a3412;background:#ffedd5;border-radius:3px;padding:0 3px}
.new-cage-emphasis{color:#5b21b6;background:#ede9fe;border-radius:3px;padding:0 3px}
.clearance-badge{display:inline-block;margin-left:6px;font-size:11px;font-weight:700;padding:1px 7px;border-radius:999px;background:#fef3c7;color:#b45309;border:1px solid #f59e0b;vertical-align:1px}
.prefix-row{display:flex;gap:10px;align-items:flex-start}
.prefix-presets{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:-4px 0 6px}
.prefix-pill{padding:2px 10px;border-radius:999px;border:1px solid #cbd5e1;background:#fff;color:#1e293b;font-size:12px;font-weight:700;cursor:pointer}
.prefix-pill:hover{border-color:#2563eb;color:#1d4ed8;background:#eff6ff}
.tag-preview{display:flex;flex-wrap:wrap;gap:2px 12px;color:#1d4ed8;font-size:13px;line-height:1.6;overflow-wrap:anywhere}
.tag-preview.is-warning{color:#92400e}
.tag-preview.is-conflict{color:#b91c1c}
.prefix-pill.active{border-color:#2563eb;background:#2563eb;color:#fff}
.saved-item-details summary{cursor:pointer;color:#1e40af;font-size:12px;margin-top:6px}
details.saved-item-details .saved-item{margin-top:6px;padding-top:6px;border-top:1px solid #e2e8f0}
/* ---------- dock shell ---------- */
/* Reserve space in one layout pass. Only the fixed panel moves during the transition. */
.work-dock{--panel-width:400px;width:40px;flex:0 0 40px;position:sticky;top:0;height:100vh;background:#fff;border-left:1px solid #dbe5f0;box-sizing:border-box;z-index:20}
.work-dock.expanded{width:var(--panel-width);flex-basis:var(--panel-width);background:#f6f8fb}
.work-panel{position:fixed;top:0;bottom:0;right:0;width:var(--panel-width);display:flex;flex-direction:column;background:#f6f8fb;border-left:1px solid #dbe5f0;box-sizing:border-box}
.work-slide-enter-active,.work-slide-leave-active{transition:transform .18s cubic-bezier(.2,.7,.25,1),opacity .14s ease-out}
.work-slide-leave-active{pointer-events:none;transition-duration:.14s}
.work-slide-enter-from,.work-slide-leave-to{transform:translateX(48px);opacity:0}
.work-retry{padding:16px;font-size:13px;color:#64748b}
.work-heading.refreshing{border-color:#93c5fd}
.work-body{overscroll-behavior:contain}
@media(prefers-reduced-motion:reduce){
  .work-slide-enter-active,.work-slide-leave-active,.work-panel .count-pill{transition:none}
  .work-panel .count-pill:hover{transform:none}
}
.work-tab{width:100%;height:100%;border:0;background:linear-gradient(180deg,#eff6ff,#dbeafe);color:#1d4ed8;cursor:pointer;font-size:14px;font-weight:600;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px}
.work-tab:hover{background:#dbeafe}
.work-tab-text{writing-mode:vertical-rl;letter-spacing:4px}
.work-tab-count{min-width:22px;height:22px;padding:0 6px;border-radius:11px;background:#dc2626;color:#fff;font-size:12px;line-height:22px;box-sizing:border-box}
.work-heading{height:60px;flex-shrink:0;padding:0 16px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #e2e8f0;background:#fff;font-size:15px}
.work-body{padding:14px;overflow:auto;min-width:0;flex:1}
.plan-selector{display:flex;gap:8px;margin-bottom:12px}
.plan-selector .el-select{flex:1;min-width:0}
.muted{font-size:12px;color:#64748b;line-height:1.7;overflow-wrap:anywhere}

/* ---------- plan summary ---------- */
.plan-hero{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:14px;box-shadow:0 1px 2px #0f172a0d}
.hero-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.hero-date{display:flex;flex-direction:column;line-height:1.2}
.hero-day{font-size:20px;font-weight:700;color:#0f172a;font-variant-numeric:tabular-nums}
.hero-week{font-size:12px;color:#64748b;margin-top:2px}
.hero-tags{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end}
.hero-label,.hero-archived{font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;background:#f1f5f9;color:#475569;white-space:nowrap}
.hero-label.tuesday{background:#dbeafe;color:#1d4ed8}
.hero-archived{background:#e2e8f0;color:#334155}
.hero-strains{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}
.strain-chip{font-size:12px;padding:2px 8px;border-radius:6px;background:#f8fafc;border:1px solid #e2e8f0;color:#334155;overflow-wrap:anywhere}
.hero-counts{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
.count-pill{display:flex;flex-direction:column;align-items:center;padding:8px 0 6px;border-radius:10px;border:1px solid transparent;background:var(--accent-bg);color:var(--accent);cursor:pointer;font:inherit;transition:transform .15s,box-shadow .15s}
.count-pill:hover{transform:translateY(-1px);box-shadow:0 2px 6px #0f172a14}
.count-pill b{font-size:20px;line-height:1.1;font-variant-numeric:tabular-nums}
.count-pill span{font-size:12px;font-weight:600}
.count-pill.empty{background:#f8fafc;color:#94a3b8}
.hero-hint{margin:10px 0 0;font-size:12px;color:#64748b;line-height:1.6}

/* ---------- warnings & status ---------- */
.warn-box{margin-top:12px;padding:10px 12px;border-radius:10px;background:#fffbeb;border:1px solid #fcd34d;border-left:4px solid #f59e0b;color:#92400e;font-size:13px}
.warn-box ul{margin:6px 0 0;padding-left:18px;line-height:1.7}
.status-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}
.status-tile{display:flex;flex-direction:column;gap:3px;padding:10px;border-radius:10px;background:#fff;border:1px solid #e2e8f0;border-top:3px solid #cbd5e1}
.status-tile.done{border-top-color:#16a34a;background:#f0fdf4}
.tile-label{font-size:12px;color:#64748b}
.tile-state{font-size:14px;font-weight:700;color:#334155}
.status-tile.done .tile-state{color:#15803d}
.tile-time{font-size:11px;color:#94a3b8;margin-bottom:4px;font-variant-numeric:tabular-nums}
.status-tile .el-button{align-self:flex-start}
.block-alert{margin-top:10px}
.status-log{margin-top:10px;font-size:12px;line-height:1.6;background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:8px 10px}
.status-log summary{cursor:pointer;color:#475569;font-weight:600}
.status-history{white-space:pre-wrap;overflow-wrap:anywhere;border-top:1px dashed #e2e8f0;padding-top:8px;margin:8px 0 0}
.status-history small{color:#94a3b8}

/* ---------- actions ---------- */
.work-actions{display:flex;flex-direction:column;gap:8px;margin:14px 0 4px}
.carryover-target{margin:0 0 12px;font-weight:600;color:#334155}
.carryover-list{max-height:52vh;min-height:76px;overflow:auto;margin-top:10px}
.carryover-list h4{margin:12px 0 5px;color:#334155;font-size:13px}
.carryover-choice{display:flex;height:auto;min-height:44px;margin:0;padding:8px 6px;border-bottom:1px solid #f1f5f9;align-items:flex-start}
.carryover-choice :deep(.el-checkbox__input){margin-top:3px}
.carryover-choice :deep(.el-checkbox__label){display:grid;white-space:normal;gap:3px;overflow-wrap:anywhere}
.carryover-choice small{color:#526079;font-size:12px}
.add-button{width:100%;height:38px;font-size:14px;font-weight:600}
.action-group{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.action-group .el-button{margin:0}
.work-tabs{margin-top:6px}

/* ---------- sections & item cards ---------- */
.work-section{margin-bottom:14px}
.section-title{display:flex;align-items:center;gap:8px;margin:6px 0 8px;font-size:14px;color:#0f172a}
.section-no{width:22px;height:22px;border-radius:6px;background:var(--accent);color:#fff;font-size:12px;display:inline-flex;align-items:center;justify-content:center}
.section-count{margin-left:auto;min-width:22px;padding:0 7px;border-radius:999px;background:var(--accent-bg);color:var(--accent);font-size:12px;line-height:20px;text-align:center}
.section-empty{margin:0 0 4px 30px;font-size:12px;color:#94a3b8;line-height:1.6}
.item-card{position:relative;background:#fff;border:1px solid #e2e8f0;border-left:4px solid var(--accent);border-radius:10px;margin:8px 0;padding:10px 12px;box-shadow:0 1px 2px #0f172a0a;overflow-wrap:anywhere}
.item-card.flagged{border-color:#fcd34d;border-left-color:var(--accent);background:#fffdf5}
.item-head{display:flex;align-items:center;gap:8px}
.item-index{flex:0 0 20px;height:20px;border-radius:50%;background:var(--accent-bg);color:var(--accent);font-size:12px;font-weight:700;display:inline-flex;align-items:center;justify-content:center}
.item-loc{display:flex;flex-wrap:wrap;align-items:center;gap:6px;min-width:0;font-size:12px}
.loc-area{color:#64748b}
.loc-coord{font-weight:700;color:#0f172a;background:#f1f5f9;border-radius:4px;padding:0 6px;font-variant-numeric:tabular-nums}
.loc-coord.pending{background:#fef3c7;color:#b45309}
.loc-cage{font-weight:700;color:var(--accent)}
.item-action{margin:8px 0 0;font-size:14px;font-weight:600;line-height:1.6;color:#1e293b}
.item-notes{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.note-chip{font-size:12px;padding:2px 8px;border-radius:6px;background:var(--accent-bg);color:#334155;line-height:1.6}
.item-warn{margin:6px 0 0;font-size:12px;color:#b45309;background:#fef3c7;border-radius:6px;padding:3px 8px}
.item-actions{display:flex;justify-content:flex-end;gap:4px;margin-top:6px}
.item-actions .el-button+.el-button{margin-left:0}
.feeding-item{padding:8px 10px;margin:6px 0;background:#fff;border:1px solid #e2e8f0;border-radius:10px;overflow-wrap:anywhere}
.feeding-item.off{opacity:.6}
.feeding-item :deep(.el-checkbox){height:auto;white-space:normal;align-items:flex-start}
.feeding-item :deep(.el-checkbox__label){white-space:normal;font-size:13px;font-weight:600}
.feeding-item details{font-size:12px;color:#64748b;line-height:1.6;margin:4px 0 0 24px}
.feeding-item summary{cursor:pointer}

/* ---------- markdown tab ---------- */
.md-toolbar{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
.md-preview{font-size:12.5px;line-height:1.75;white-space:pre-wrap;overflow-wrap:anywhere;background:#0f172a;color:#e2e8f0;padding:14px;border-radius:10px;margin:0}
.md-render{background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:14px 16px;font-size:13px;line-height:1.7;color:#1e293b;overflow-wrap:anywhere}
.md-render :deep(h1){font-size:17px;margin:0 0 10px;color:#0f172a}
.md-render :deep(h2){font-size:14px;margin:16px 0 6px;padding-bottom:4px;border-bottom:1px solid #e2e8f0;color:#174d89}
.md-render :deep(blockquote){margin:8px 0;padding:8px 12px;background:#f8fafc;border-left:4px solid #93c5fd;border-radius:6px;color:#334155}
.md-render :deep(blockquote:has(.md-bullet)){background:#fffbeb;border-left-color:#f59e0b;color:#92400e}
.md-render :deep(.md-bullet)::before{content:'• '}
.md-render :deep(hr){border:0;border-top:1px dashed #cbd5e1;margin:12px 0}
.md-render :deep(ol){padding-left:22px;margin:4px 0}
.md-render :deep(ol>li){margin:6px 0}
.md-render :deep(.md-head){font-weight:700}
.md-render :deep(.md-note){font-size:12px;color:#64748b}
.md-render :deep(.md-note)::before{content:'– '}
.md-render :deep(ul){list-style:none;padding-left:4px;margin:4px 0}
.md-render :deep(.md-task){display:flex;gap:8px;align-items:flex-start;margin:4px 0}
.md-render :deep(.md-box){flex:0 0 13px;height:13px;margin-top:4px;border:1.5px solid #94a3b8;border-radius:3px}
.md-render :deep(p){margin:4px 0}

/* ---------- footer & dialogs ---------- */
.plan-footer{display:flex;gap:8px;margin-top:8px;padding-top:12px;border-top:1px solid #e2e8f0}
.plan-footer .el-button{flex:1;margin:0}
.saved-path{margin-top:8px}
.new-cage-button{margin-top:8px}
.el-dialog .el-select{width:100%}
@media(max-width:1100px){
  .work-dock,.work-dock.expanded{width:32px;flex-basis:32px;--panel-width:min(440px,96vw)}
  .work-dock.expanded{z-index:1000}
  .work-panel{box-shadow:-8px 0 30px #0002}
  .work-tab{font-size:12px}
}
</style>
