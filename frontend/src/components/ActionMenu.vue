<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue'
import { t } from '../i18n'

defineProps<{ name: string; disabled?: boolean }>()
const trigger = ref<HTMLButtonElement>()
const panel = ref<HTMLDivElement>()
const open = ref(false)

function close(restore = true) {
  panel.value?.hidePopover()
  if (restore) trigger.value?.focus()
}

function position() {
  if (!trigger.value || !panel.value) return
  const rect = trigger.value.getBoundingClientRect()
  if (rect.bottom < 0 || rect.top > window.innerHeight) return close(false)
  const { offsetWidth: width, offsetHeight: height } = panel.value
  const top = rect.bottom + 4 + height <= window.innerHeight ? rect.bottom + 4 : rect.top - height - 4
  panel.value.style.top = Math.max(8, top) + 'px'
  panel.value.style.left = Math.max(8, rect.right - width) + 'px'
}

function cleanup() {
  window.removeEventListener('scroll', position, true)
  window.removeEventListener('resize', position)
}
onBeforeUnmount(cleanup)

function beforeToggle(event: Event) {
  open.value = (event as ToggleEvent).newState === 'open'
  if (!open.value) cleanup()
}

function toggle(last = false) {
  if (open.value) return close()
  panel.value?.showPopover()
  position()
  window.addEventListener('scroll', position, true)
  window.addEventListener('resize', position)
  focusItem(last ? -1 : 0)
}

function focusItem(index: number) {
  const items = panel.value?.querySelectorAll('button:not(:disabled)')
  if (items?.length) (items[(index + items.length) % items.length] as HTMLButtonElement).focus({ preventScroll: true })
}

function navigate(event: KeyboardEvent) {
  const items = Array.from(panel.value?.querySelectorAll('button:not(:disabled)') ?? [])
  const i = items.indexOf(document.activeElement!)
  switch (event.key) {
    case 'ArrowUp': focusItem(i - 1); break
    case 'ArrowDown': focusItem(i + 1); break
    case 'Home': focusItem(0); break
    case 'End': focusItem(-1); break
    case 'Escape': event.stopPropagation(); close(); break
    case 'Tab': close(); return
    default: return
  }
  event.preventDefault()
}
</script>

<template>
  <button ref="trigger" type="button" class="icon-btn more-trigger" :disabled="disabled"
    :aria-label="t('common.moreActions', { name })" aria-haspopup="menu" :aria-expanded="open"
    @click="toggle()" @keydown.down.prevent="toggle()" @keydown.up.prevent="toggle(true)">
    <svg width="20" height="20" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
      <circle cx="10" cy="4" r="1.7" />
      <circle cx="10" cy="10" r="1.7" />
      <circle cx="10" cy="16" r="1.7" />
    </svg>
  </button>
  <div ref="panel" popover="auto" class="action-popover" role="menu" :aria-label="name"
    @beforetoggle="beforeToggle"
    @keydown="navigate" @click="close()">
    <slot />
  </div>
</template>

<style scoped>
.more-trigger { flex: none; }
.more-trigger[aria-expanded=true] { color: var(--primary); background: var(--primary-soft); }
.action-popover {
  position: fixed; inset: auto; margin: 0; padding: 5px; min-width: 152px;
  max-height: calc(100dvh - 16px); overflow-y: auto; border-radius: 11px;
  border: 1px solid var(--border); background: var(--surface); color: var(--text);
  box-shadow: var(--shadow-md);
}
.action-popover :slotted(button) {
  display: flex; align-items: center; gap: 10px; width: 100%; min-height: 38px;
  padding: 8px 12px; border: none; border-radius: 7px; background: transparent;
  color: inherit; font-size: 14px; cursor: pointer; text-align: left;
}
.action-popover :slotted(button:is(:hover, :focus-visible)) { background: var(--hover-strong); }
.action-popover :slotted(button.danger) { color: var(--danger); }
.action-popover :slotted(button.danger:is(:hover, :focus-visible)) { background: var(--danger-soft); }
</style>
