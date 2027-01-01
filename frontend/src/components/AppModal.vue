<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { Close } from '@element-plus/icons-vue'
import { t } from '../i18n'

const props = defineProps<{
  open: boolean
  title: string
  width?: string
  trapFocus?: boolean
}>()

const emit = defineEmits<{ close: [] }>()

const overlay = ref<HTMLElement | null>(null)

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return
  const dialogs = document.querySelectorAll('body > .modal-overlay')
  if (dialogs[dialogs.length - 1] === overlay.value) emit('close')
}

function onTab(event: KeyboardEvent): void {
  if (!props.trapFocus || event.defaultPrevented) return
  const dialog = event.currentTarget as HTMLElement
  const controls = Array.from(dialog.querySelectorAll<HTMLElement>(
    'button, input, textarea, select, a[href], [tabindex]',
  )).filter((el) => el.tabIndex >= 0 && !el.matches(':disabled') && el.getClientRects().length)
  const first = controls[0]
  const last = controls[controls.length - 1]
  if (first && document.activeElement === (event.shiftKey ? first : last)) {
    event.preventDefault()
    const target = event.shiftKey ? last : first
    target.focus()
  }
}

watch(
  () => props.open,
  (open) => {
    if (open) {
      window.addEventListener('keydown', onKeydown)
    } else {
      window.removeEventListener('keydown', onKeydown)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      ref="overlay"
      class="modal-overlay modal-overlay-center"
      @mousedown.self="emit('close')"
    >
      <div class="modal-card" role="dialog" :aria-label="title" aria-modal="true" :style="{ maxWidth: width || '520px' }" @keydown.tab="onTab">
        <header class="modal-header">
          <h3>{{ title }}</h3>
          <slot name="actions" />
          <button class="modal-close" :aria-label="t('common.close')" @click="emit('close')">
            <Close class="icon" />
          </button>
        </header>
        <div class="modal-body">
          <slot />
        </div>
        <footer v-if="$slots.footer" class="modal-footer">
          <slot name="footer" />
        </footer>
      </div>
    </div>
  </Teleport>
</template>
