import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  provideGlobalConfig, ElLoadingDirective, ElAlert, ElAutocomplete, ElBadge, ElButton, ElCalendar, ElCheckbox, ElCheckboxGroup,
  ElCollapse, ElCollapseItem, ElColorPicker, ElDatePicker, ElDescriptions, ElDescriptionsItem,
  ElDialog, ElDivider, ElDrawer, ElDropdown, ElDropdownItem, ElDropdownMenu, ElEmpty, ElForm,
  ElFormItem, ElIcon, ElInput, ElInputNumber, ElOption, ElOptionGroup, ElPagination, ElPopconfirm,
  ElPopover, ElProgress, ElRadio, ElRadioButton, ElRadioGroup, ElSelect, ElSelectV2, ElSlider,
  ElSwitch, ElTabPane, ElTable, ElTableColumn, ElTabs, ElTag, ElUpload
} from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import {
  Aim, ArrowDown, ArrowLeft, ArrowUp, Bell, Calendar, DataAnalysis, Document, Download,
  Expand, Filter, Fold, Grid, House, List, Menu, Plus, Setting, Sort, Tickets, UploadFilled, User, Van, Warning
} from '@element-plus/icons-vue'

import App from './App.vue'
import router from './router'
import './style.css'

// Tables size columns to their content by default; editable grids opt back into fixed layout.
ElTable.props.tableLayout.default = 'auto'

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.use(router)
// Register only what is used. Loading the full icon library slows down first paint.
provideGlobalConfig({ locale: zhCn }, app, true)
app.directive('loading', ElLoadingDirective)
for (const component of [
  ElAlert, ElAutocomplete, ElBadge, ElButton, ElCalendar, ElCheckbox, ElCheckboxGroup,
  ElCollapse, ElCollapseItem, ElColorPicker, ElDatePicker, ElDescriptions, ElDescriptionsItem,
  ElDialog, ElDivider, ElDrawer, ElDropdown, ElDropdownItem, ElDropdownMenu, ElEmpty, ElForm,
  ElFormItem, ElIcon, ElInput, ElInputNumber, ElOption, ElOptionGroup, ElPagination, ElPopconfirm,
  ElPopover, ElProgress, ElRadio, ElRadioButton, ElRadioGroup, ElSelect, ElSelectV2, ElSlider,
  ElSwitch, ElTabPane, ElTable, ElTableColumn, ElTabs, ElTag, ElUpload
]) app.component(component.name, component)
for (const [name, icon] of Object.entries({
  Aim, ArrowDown, ArrowLeft, ArrowUp, Bell, Calendar, DataAnalysis, Document, Download,
  Expand, Filter, Fold, Grid, House, List, Menu, Plus, Setting, Sort, Tickets, UploadFilled, User, Van, Warning
})) app.component(name, icon)

app.mount('#app')
