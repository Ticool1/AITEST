<script setup lang="ts">
import { ref, watch } from 'vue'

const props = defineProps<{
  src?: string
  size?: number
}>()

const showImage = ref(Boolean((props.src || '').trim()))

watch(
  () => props.src,
  (url) => {
    showImage.value = Boolean((url || '').trim())
  },
)

const onImgError = () => {
  showImage.value = false
}
</script>

<template>
  <span
    class="user-avatar"
    :style="size ? { width: `${size}px`, height: `${size}px` } : undefined"
    aria-hidden="true"
  >
    <img
      v-if="showImage && src"
      :src="src"
      alt=""
      class="user-avatar__img"
      referrerpolicy="no-referrer"
      @error="onImgError"
    />
    <svg
      v-else
      class="user-avatar__icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
    >
      <circle cx="12" cy="8" r="4" />
      <path d="M5 20c1.5-3.5 4.5-5 7-5s5.5 1.5 7 5" />
    </svg>
  </span>
</template>

<style scoped>
.user-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border-radius: 10px;
  border: 1px solid var(--border-accent);
  background: var(--surface-btn-icon);
  color: var(--text-accent);
  overflow: hidden;
}
.user-avatar__img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.user-avatar__icon {
  width: 22px;
  height: 22px;
}
</style>
