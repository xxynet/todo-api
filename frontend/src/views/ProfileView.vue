<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { ArrowRight, Bell, Key, Clock, Lock, User } from '@element-plus/icons-vue'
import { getErrorMessage } from '../api/client'
import { getMyActivity, updateMe } from '../api/users'
import type { ActivityDay } from '../api/types'
import { useSession } from '../stores/session'
import { toast } from '../composables/toast'
import { formatDateTime, parseApiDate } from '../utils/datetime'
import { t } from '../i18n'
import ActivityHeatmap from '../components/ActivityHeatmap.vue'
import AppModal from '../components/AppModal.vue'
import AccessKeysModal from '../components/AccessKeysModal.vue'
import HistoryModal from '../components/HistoryModal.vue'

import NotificationsModal from '../components/NotificationsModal.vue'

const notificationsOpen = ref(false)
const notificationsTrigger = ref<HTMLButtonElement>()

async function closeNotifications() {
  notificationsOpen.value = false
  await nextTick()
  notificationsTrigger.value?.focus()
}

const keysOpen = ref(false)
const historyOpen = ref(false)
const session = useSession()

const user = computed(() => session.user.value)

const activity = ref<ActivityDay[] | null>(null)
const activityFailed = ref(false)

onMounted(async () => {
  try {
    activity.value = (await getMyActivity()).days
  } catch {
    activityFailed.value = true
  }
})

const avatarText = computed(() => {
  const nickname = user.value?.nickname ?? ''
  return nickname ? nickname.slice(0, 1).toUpperCase() : '?'
})

const tokenExpiresAt = computed(() => {
  const parsed = parseApiDate(session.expiresAt.value)
  return parsed ? formatDateTime(parsed) : t('profile.unknown')
})

const nicknameForm = reactive({ nickname: '' })
const nicknameError = ref('')
const nicknameSaving = ref(false)

const passwordForm = reactive({ password: '', confirmPassword: '' })
const passwordErrors = reactive({ password: '', confirmPassword: '' })
const passwordSaving = ref(false)

const editor = ref<'nickname' | 'password' | null>(null)
const saving = computed(() => nicknameSaving.value || passwordSaving.value)
const firstInput = ref<HTMLInputElement>()
let trigger: HTMLButtonElement | null = null

async function openEditor(field: 'nickname' | 'password', event: MouseEvent) {
  trigger = event.currentTarget as HTMLButtonElement
  nicknameForm.nickname = user.value?.nickname ?? ''
  editor.value = field
  await nextTick()
  firstInput.value?.focus()
}

function closeEditor() {
  editor.value = null
  nicknameError.value = ''
  passwordForm.password = ''
  passwordForm.confirmPassword = ''
  passwordErrors.password = ''
  passwordErrors.confirmPassword = ''
  void nextTick(() => trigger?.focus())
}

async function saveNickname(): Promise<void> {
  if (nicknameSaving.value) return
  nicknameError.value = ''
  const nickname = nicknameForm.nickname.trim()
  if (!nickname) {
    nicknameError.value = t('profile.error.nicknameRequired')
    return
  }
  if (nickname.length > 100) {
    nicknameError.value = t('profile.error.nicknameLong')
    return
  }
  if (nickname === user.value?.nickname) {
    closeEditor()
    toast.info(t('profile.nicknameUnchanged'))
    return
  }
  nicknameSaving.value = true
  try {
    const updated = await updateMe({ nickname })
    session.setUser(updated)
    closeEditor()
    toast.success(t('profile.nicknameUpdated'))
  } catch (error) {
    nicknameError.value = getErrorMessage(error)
  } finally {
    nicknameSaving.value = false
  }
}

async function savePassword(): Promise<void> {
  if (passwordSaving.value) return
  passwordErrors.password = ''
  passwordErrors.confirmPassword = ''
  if (passwordForm.password.length < 8) {
    passwordErrors.password = t('auth.validate.passwordShort')
    return
  }
  if (passwordForm.password.length > 128) {
    passwordErrors.password = t('auth.validate.passwordLong')
    return
  }
  if (passwordForm.confirmPassword !== passwordForm.password) {
    passwordErrors.confirmPassword = t('auth.validate.confirmMismatch')
    return
  }
  passwordSaving.value = true
  try {
    await updateMe({ password: passwordForm.password })
    toast.success(t('profile.passwordUpdated'))
    closeEditor()
  } catch (error) {
    toast.error(getErrorMessage(error))
  } finally {
    passwordSaving.value = false
  }
}
</script>

<template>
  <div class="page profile-page" v-if="user">
    <header class="todos-header">
      <div>
        <h1>{{ t('profile.title') }}</h1>
        <p class="muted">{{ t('profile.subtitle') }}</p>
      </div>
    </header>

    <div class="profile-grid" :inert="!!editor || keysOpen || historyOpen || notificationsOpen">
      <section class="card profile-card">
        <div class="profile-identity">
          <span class="avatar">{{ avatarText }}</span>
          <div>
            <h2 class="profile-nickname">{{ user.nickname }}</h2>
            <p class="muted mono">@{{ user.id }}</p>
          </div>
          <span class="chip" :class="user.role === 'admin' ? 'chip-role-edit' : 'chip-role-view'">
            {{ user.role === 'admin' ? t('role.admin') : t('role.user') }}
          </span>
        </div>
        <dl class="profile-facts">
          <div>
            <dt>{{ t('profile.registeredAt') }}</dt>
            <dd>{{ formatDateTime(user.created_at) }}</dd>
          </div>
          <div>
            <dt>{{ t('profile.updatedAt') }}</dt>
            <dd>{{ formatDateTime(user.updated_at) }}</dd>
          </div>
          <div>
            <dt>{{ t('profile.tokenExpires') }}</dt>
            <dd>{{ tokenExpiresAt }}</dd>
          </div>
        </dl>
      </section>
      <div class="card profile-settings">
        <button type="button" aria-haspopup="dialog" @click="openEditor('nickname', $event)">
          <User class="icon" />
          {{ t('profile.nicknameTitle') }}
          <ArrowRight class="icon" />
        </button>
        <button type="button" aria-haspopup="dialog" @click="openEditor('password', $event)">
          <Lock class="icon" />
          {{ t('profile.passwordTitle') }}
          <ArrowRight class="icon" />
        </button>
        <button ref="notificationsTrigger" type="button" aria-haspopup="dialog" @click="notificationsOpen = true">
          <Bell class="icon" />{{ t('notify.title') }}<ArrowRight class="icon" />
        </button>
        <button type="button" aria-haspopup="dialog" @click="keysOpen = true">
          <Key class="icon" />{{ t('keys.title') }}<ArrowRight class="icon" />
        </button>
        <button type="button" aria-haspopup="dialog" @click="historyOpen = true">
          <Clock class="icon" />{{ t('history.title') }}<ArrowRight class="icon" />
        </button>
      </div>

      <ActivityHeatmap v-if="activity" :days="activity" />
      <section v-else class="card profile-section">
        <h3>{{ t('profile.heatmap.title') }}</h3>
        <p class="muted">{{ activityFailed ? t('profile.heatmap.loadFailed') : t('common.loading') }}</p>
      </section>

    </div>

    <NotificationsModal v-if="notificationsOpen" @close="closeNotifications" />
    <AccessKeysModal :open="keysOpen" @close="keysOpen = false" />
    <HistoryModal :open="historyOpen" @close="historyOpen = false" />
    <AppModal
      :open="!!editor"
      :title="editor === 'nickname' ? t('profile.nicknameTitle') : t('profile.passwordTitle')"
      width="440px"
      trap-focus
      @close="!saving && closeEditor()"
    >
      <form class="form profile-editor" novalidate @submit.prevent="editor === 'nickname' ? saveNickname() : savePassword()">
        <template v-if="editor === 'nickname'">
          <div class="field">
            <label for="profile-nickname">{{ t('profile.nicknameLabel') }}</label>
            <input
              id="profile-nickname"
              ref="firstInput"
              v-model="nicknameForm.nickname"
              type="text"
              maxlength="100"
              :class="{ invalid: nicknameError }"
            />
            <p v-if="nicknameError" class="field-error">{{ nicknameError }}</p>
          </div>
        </template>
        <template v-else>
          <div class="field">
            <label for="profile-password">{{ t('profile.passwordLabel') }}</label>
            <input
              id="profile-password"
              ref="firstInput"
              v-model="passwordForm.password"
              type="password"
              maxlength="128"
              autocomplete="new-password"
              :placeholder="t('placeholder.passwordMin')"
              :class="{ invalid: passwordErrors.password }"
            />
            <p v-if="passwordErrors.password" class="field-error">{{ passwordErrors.password }}</p>
          </div>
          <div class="field">
            <label for="profile-confirm">{{ t('profile.passwordConfirmLabel') }}</label>
            <input
              id="profile-confirm"
              v-model="passwordForm.confirmPassword"
              type="password"
              maxlength="128"
              autocomplete="new-password"
              :placeholder="t('placeholder.confirmNewPassword')"
              :class="{ invalid: passwordErrors.confirmPassword }"
            />
            <p v-if="passwordErrors.confirmPassword" class="field-error">
              {{ passwordErrors.confirmPassword }}
            </p>
          </div>
        </template>
        <footer class="form-actions">
          <button type="button" class="btn" :disabled="saving" @click="closeEditor">{{ t('common.cancel') }}</button>
          <button type="submit" class="btn btn-primary" :disabled="saving">
            {{ saving ? t('common.saving') : editor === 'nickname' ? t('profile.nicknameSave') : t('profile.passwordSubmit') }}
          </button>
        </footer>
      </form>
    </AppModal>
  </div>
</template>
