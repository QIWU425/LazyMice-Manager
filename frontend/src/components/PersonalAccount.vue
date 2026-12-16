<template>
  <div class="personal-account">
    <el-dropdown trigger="click" @command="command">
      <el-button plain size="small" aria-label="个人账号菜单">{{ roleName }}：{{ auth.user?.display_name || auth.user?.username }} ▾</el-button>
      <template #dropdown><el-dropdown-menu>
        <el-dropdown-item command="profile">修改个人资料</el-dropdown-item>
        <el-dropdown-item command="password">修改密码</el-dropdown-item>
        <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
      </el-dropdown-menu></template>
    </el-dropdown>
    <el-dialog v-model="open" title="我的账号" width="min(520px, 94vw)" :close-on-click-modal="!busy" @closed="resetPasswords">
      <el-tabs v-model="tab">
        <el-tab-pane label="个人资料" name="profile">
          <el-form label-position="top" @submit.prevent="saveProfile">
            <el-form-item label="登录账号"><el-input :model-value="auth.user?.username" disabled/></el-form-item>
            <el-form-item label="显示名称"><el-input v-model="profile.display_name" maxlength="64" aria-label="显示名称"/></el-form-item>
            <el-form-item label="邮箱"><el-input v-model="profile.email" maxlength="128" autocomplete="email" placeholder="可留空" aria-label="邮箱"/></el-form-item>
            <el-form-item label="手机"><el-input v-model="profile.phone" maxlength="64" autocomplete="tel" placeholder="可留空" aria-label="手机"/></el-form-item>
            <p class="profile-hint">邮箱和手机仅本人及管理员可见。</p>
          </el-form>
        </el-tab-pane>
        <el-tab-pane label="修改密码" name="password">
          <el-form label-position="top" @submit.prevent="savePassword">
            <el-form-item label="原密码"><el-input v-model="password.old_password" type="password" show-password autocomplete="current-password" aria-label="原密码"/></el-form-item>
            <el-form-item label="新密码"><el-input v-model="password.new_password" type="password" show-password maxlength="128" autocomplete="new-password" placeholder="至少8位" aria-label="新密码"/></el-form-item>
            <el-form-item label="再次输入新密码"><el-input v-model="password.confirm_password" type="password" show-password maxlength="128" autocomplete="new-password" aria-label="再次输入新密码"/></el-form-item>
            <p class="profile-hint">修改后，当前及其他设备上的登录会失效，请使用新密码重新登录。</p>
          </el-form>
        </el-tab-pane>
      </el-tabs>
      <template #footer><el-button :disabled="busy" @click="open=false">取消</el-button><el-button type="primary" :loading="busy" @click="tab==='profile'?saveProfile():savePassword()">{{ tab==='profile'?'保存资料':'确认修改密码' }}</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { authApi } from '@/api'
import { apiErrorMessage } from '@/utils/apiError'
const auth=useAuthStore(),open=ref(false),tab=ref('profile'),busy=ref(false)
const profile=reactive({display_name:'',email:'',phone:''}),password=reactive({old_password:'',new_password:'',confirm_password:''})
const roleName=computed(()=>auth.isAdmin?'管理员':auth.canManageLab?'品系负责人':'只读用户')
function resetPasswords(){Object.assign(password,{old_password:'',new_password:'',confirm_password:''})}
async function command(value){
  if(value==='logout'){auth.logout();return}
  tab.value=value;resetPasswords();busy.value=true
  try{const user=await authApi.getMe();Object.assign(profile,{display_name:user.display_name||user.username,email:user.email||'',phone:user.phone||''});open.value=true}
  catch(e){ElMessage.error(apiErrorMessage(e,'读取个人资料失败'))}finally{busy.value=false}
}
async function saveProfile(){
  if(!profile.display_name.trim())return ElMessage.warning('请填写显示名称')
  busy.value=true
  try{await authApi.updateMe({...profile});await auth.fetchMe();ElMessage.success('个人资料已保存');open.value=false}
  catch(e){ElMessage.error(apiErrorMessage(e,'保存失败，请重试'))}finally{busy.value=false}
}
async function savePassword(){
  if(!password.old_password)return ElMessage.warning('请输入原密码')
  if(password.new_password.trim().length<8)return ElMessage.warning('新密码至少8位')
  if(password.new_password!==password.confirm_password)return ElMessage.warning('两次输入的新密码不一致')
  busy.value=true
  try{await authApi.updateMyPassword({...password});open.value=false;resetPasswords();auth.logout();ElMessage.success('密码已修改，请重新登录')}
  catch(e){ElMessage.error(apiErrorMessage(e,'修改失败，请重试'))}finally{busy.value=false}
}
</script>

<style scoped>
.profile-hint{font-size:13px;line-height:1.7;color:#64748b}.personal-account{min-width:0}
</style>
