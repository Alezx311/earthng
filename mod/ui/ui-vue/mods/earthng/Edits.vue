<template>
  <div class="eng-card">
    <div class="eng-head">
      <span class="eng-title">{{ T.title }}</span>
      <span class="eng-sub">{{ T.sub }}</span>
    </div>
    <div class="eng-body">
      <div class="eng-info">{{ T.about }}</div>
      <div class="eng-bar">
        <button class="eng-btn" bng-nav-item @click="world('editPlace')">{{ T.editHere }}</button>
      </div>
      <div v-if="!data" class="eng-empty">{{ T.empty }}</div>
      <template v-else>
        <div v-if="!layers.length" class="eng-empty">{{ T.none }}</div>
        <div v-for="(layer, n) in layers" :key="layer.name" class="eng-group">
          <div class="eng-info">
            <strong>{{ layer.title || layer.name }}</strong>
            <span class="eng-mono"> · {{ layer.name }}</span>
            <span> · {{ layer.shared ? T.shared : T.own }}</span>
            <span> · {{ layer.count }} {{ T.edits }}</span>
            <span v-if="layer.off" class="eng-state"> · {{ T.off }}</span>
            <div v-if="layer.error" class="eng-mono">{{ layer.error }}</div>
            <div v-if="layer.skipped" class="eng-mono">{{ layer.skipped }} {{ T.skipped }} {{ layer.skippedWhy }}</div>
          </div>
          <div class="eng-bar">
            <button class="eng-btn" :class="{ on: !layer.off }" bng-nav-item
              @click="world('editsOff', layer.name, !layer.off)">{{ layer.off ? T.turnOn : T.turnOff }}</button>
            <button class="eng-btn" :disabled="n === 0" bng-nav-item
              @click="world('editsMove', layer.name, -1)">{{ T.up }}</button>
            <button class="eng-btn" :disabled="n === layers.length - 1" bng-nav-item
              @click="world('editsMove', layer.name, 1)">{{ T.down }}</button>
            <button v-if="!layer.shared" class="eng-btn" bng-nav-item
              @click="world('editsExport', layer.name, shareName(layer.name))">{{ T.share }}</button>
          </div>
          <div v-if="list(layer.backups).length" class="eng-bar">
            <span class="eng-info">{{ T.copies }}</span>
            <button v-for="b in list(layer.backups)" :key="b.n" class="eng-btn" bng-nav-item
              @click="world('editsRestore', layer.name, b.n)">{{ when(b.savedAt) }} · {{ b.count }}</button>
          </div>
        </div>
        <div class="eng-info">{{ T.order }}</div>
        <div v-if="data.note" class="eng-info eng-mono">{{ data.note }}</div>
        <div v-for="err in list(data.errors)" :key="err" class="eng-info eng-mono">{{ err }}</div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from "vue"
import { useBridge } from "@/bridge"
import { list, world } from "./call.js"
import { ensureStyle } from "./style.js"

// The layers of the player's edits (editstore.lua): own ones (settings/earthng/edits) and shared
// ones (a mod or a pack brings /earthng/edits/<name>/edits.json). The page turns a layer on or off,
// moves it in the order (a later layer wins over an earlier one's edit of the same feature) and
// shares an own layer as a mod folder. "Edit this place" opens the edit tool in the game
// (editplay.lua); in the World Editor it is Window > EarthNG edit. EarthNGEdits carries the list.
ensureStyle()
const { events } = useBridge()
const data = ref(null)

const lang = computed(() => (data.value?.lang === "en" ? "en" : "uk"))
const layers = computed(() => list(data.value?.layers))
const T = computed(() => lang.value === "en"
  ? {
      title: "Edits", sub: "layers", empty: "The layers appear once the mod has loaded.",
      about: "Your changes to the map. Edit this place (Alt+E) opens the tool in the game; in the World Editor it is Window > EarthNG edit.",
      editHere: "Edit this place",
      none: "No edits yet.", shared: "shared", own: "yours", edits: "edits", off: "off",
      turnOn: "Turn on", turnOff: "Turn off", up: "Earlier", down: "Later", share: "Share as a mod",
      order: "Layers apply top to bottom: a later layer wins.",
      copies: "Put back a copy:",
      skipped: "edit(s) of this layer left out, the others apply. This version cannot read them; the first:",
    }
  : {
      title: "Правки", sub: "шари", empty: "Шари з’являться, щойно мод завантажиться.",
      about: "Ваші зміни карти. «Редагувати це місце» (Alt+E) відкриває інструмент просто в грі; у World Editor це Window > EarthNG edit.",
      editHere: "Редагувати це місце",
      none: "Правок ще немає.", shared: "спільний", own: "ваш", edits: "правок", off: "вимкнено",
      turnOn: "Увімкнути", turnOff: "Вимкнути", up: "Раніше", down: "Пізніше", share: "Поділитися як мод",
      order: "Шари діють згори донизу: нижчий перемагає.",
      copies: "Повернути копію:",
      skipped: "правок цього шару пропущено, решта діє. Ця версія їх не читає; перша:",
    })

// the shared copy's name: the layer's own, 'mine' becomes 'mine-shared' (a name of letters,
// digits, - and _ only: call.js sends nothing else)
function shareName(name) {
  return name === "mine" ? "mine-shared" : name + "-shared"
}

// a copy's time (os.time() seconds) as the clock shows it
function when(t) {
  if (!t) return "?"
  const d = new Date(t * 1000)
  return d.toLocaleDateString() + " " + d.toLocaleTimeString().slice(0, 5)
}

function onEdits(payload) {
  data.value = payload
}

onMounted(() => {
  events.on("EarthNGEdits", onEdits)
  world("editsList")
})
onUnmounted(() => events.off("EarthNGEdits", onEdits))
</script>
