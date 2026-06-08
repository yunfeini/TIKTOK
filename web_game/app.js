let gameState = null
let selectedRegion = 'wetland'
let selectedIngredients = new Set()
let selectedTool = null
let steps = []

function el(q){ return document.querySelector(q) }

function assetPath(path){
  if(!path) return '/static/assets/guest.svg'
  if(path.startsWith('/assets/')) return path.replace('/assets/','/static/assets/')
  if(path.startsWith('/static/')) return path
  return `/static/assets/${path}`
}

function log(message){
  const node = el('#log')
  node.textContent = `${message}\n${node.textContent}`
}

function setLoading(isLoading){
  el('#cookingOverlay').hidden = !isLoading
  el('#feedBtn').disabled = isLoading || selectedIngredients.size === 0 || !!(gameState && gameState.game_over)
  el('#forageBtn').disabled = isLoading || !!(gameState && gameState.game_over)
  el('#companionBtn').disabled = isLoading || !!(gameState && gameState.game_over)
}

async function api(path, options = {}){
  const response = await fetch(path, {
    headers: {'Content-Type':'application/json'},
    ...options,
  })
  if(!response.ok) throw new Error(`${path} ${response.status}`)
  return response.json()
}

function meterColor(value){
  if(value <= 25) return 'var(--bad)'
  if(value <= 55) return 'var(--warn)'
  return 'var(--good)'
}

function renderState(state){
  gameState = state
  el('#runLabel').textContent = `第${state.run || state.meta?.run || 1}周目`
  el('#dayLabel').textContent = `第${state.day}天`
  el('#slotLabel').textContent = state.time_slot.label
  el('#rescueLabel').textContent = state.game_over ? '周目结束' : `距离救援 ${state.days_to_rescue} 天`
  el('#sampleLabel').textContent = `样本 ${state.meta?.samples ?? 0}`

  for(const key of ['hunger','health','mood']){
    const value = state[key]
    el(`#${key}Text`).textContent = value
    const bar = el(`#${key}Bar`)
    bar.style.width = `${value}%`
    bar.style.background = meterColor(value)
  }

  el('#reviewArea').textContent = state.ending || state.last_review || ''
  el('#cookingDescription').textContent = state.last_cooking_description || '厨房托盘还是空的。'
  renderRegions(state.regions || {})
  renderTools(state.tools || [])
  renderShop(state.shop || {})
  renderInventory(state.inventory || [])
  renderDish(state.last_dish)

  const disabled = !!state.game_over
  el('#forageBtn').disabled = disabled
  el('#companionBtn').disabled = disabled
  el('#feedBtn').disabled = disabled || selectedIngredients.size === 0
}

function selectedIngredientId(){
  return Array.from(selectedIngredients)[0] || null
}

function renderShop(shop){
  const panel = el('#shopPanel')
  const list = el('#shopList')
  list.innerHTML = ''
  if(!shop.unlocked){
    panel.classList.add('locked')
    list.textContent = '死亡后开启。'
    return
  }
  panel.classList.remove('locked')
  ;(shop.items || []).forEach(item=>{
    const owned = shop.owned_items?.[item.id] || 0
    const row = document.createElement('div')
    row.className = `shop-item ${item.unlocked ? '' : 'locked'}`
    row.innerHTML = `
      <div>
        <strong>${item.name}</strong>
        <small>${item.desc}</small>
        <em>价格 ${item.cost} 样本 · 持有 ${owned}</em>
      </div>
      <button data-buy="${item.id}" ${item.unlocked ? '' : 'disabled'}>购买</button>
      <button data-use="${item.id}" ${owned > 0 && selectedIngredients.size === 1 ? '' : 'disabled'}>使用</button>
    `
    row.querySelector('[data-buy]').addEventListener('click', ()=>buyItem(item.id))
    row.querySelector('[data-use]').addEventListener('click', ()=>useItem(item.id))
    list.appendChild(row)
  })
}

function renderRegions(regions){
  const map = el('#regionMap')
  map.innerHTML = ''
  Object.entries(regions).forEach(([key, region])=>{
    const btn = document.createElement('button')
    btn.className = `region-node ${key === selectedRegion ? 'active' : ''}`
    btn.dataset.region = key
    btn.textContent = region.name
    btn.addEventListener('mouseenter', ()=>renderRegionInfo(key, region))
    btn.addEventListener('click', ()=>{
      selectedRegion = key
      renderRegions(regions)
      renderRegionInfo(key, region)
    })
    map.appendChild(btn)
  })
  if(regions[selectedRegion]) renderRegionInfo(selectedRegion, regions[selectedRegion])
}

function renderRegionInfo(key, region){
  el('#regionName').textContent = region.name
  el('#regionDesc').textContent = region.desc
  const bias = el('#regionBias')
  bias.innerHTML = ''
  Object.entries(region.bias || {}).forEach(([name, value])=>{
    const chip = document.createElement('span')
    chip.textContent = `${name}: ${value}`
    bias.appendChild(chip)
  })
}

function renderTools(tools){
  const list = el('#toolList')
  list.innerHTML = ''
  tools.forEach(tool=>{
    const btn = document.createElement('button')
    btn.className = `tool-btn ${selectedTool && selectedTool.id === tool.id ? 'active' : ''}`
    btn.textContent = tool.name
    btn.title = `添加步骤：${tool.action}`
    btn.addEventListener('click', ()=>{
      selectedTool = tool
      steps.push({action: tool.action, targets: ['all']})
      renderTools(tools)
      log(`厨具步骤：${tool.name} -> ${tool.action}`)
    })
    list.appendChild(btn)
  })
}

function renderInventory(items){
  const grid = el('#inventoryGrid')
  grid.innerHTML = ''
  if(items.length === 0){
    const empty = document.createElement('p')
    empty.textContent = '背包为空。先选择地区采集，或陪婕梅尼度过这一回合。'
    grid.appendChild(empty)
    return
  }
  items.forEach(item=>{
    const profile = item.profile || {}
    const card = document.createElement('div')
    card.className = `item-card ${selectedIngredients.has(item.id) ? 'active' : ''}`
    card.innerHTML = `
      <img src="${assetPath(item.image)}" alt="">
      <strong>${item.name}</strong>
      <small>${item.region_name || ''}</small>
      <em>${item.desc || '未知异星食材'}</em>
      <span>色${profile.color ?? '?'} 香${profile.aroma ?? '?'} 味${profile.flavor ?? '?'} 营${profile.nutrition ?? '?'} 毒${profile.toxicity ?? '?'}</span>
    `
    card.addEventListener('click', ()=>{
      if(selectedIngredients.has(item.id)) selectedIngredients.delete(item.id)
      else selectedIngredients.add(item.id)
      renderInventory(gameState.inventory || [])
      renderShop(gameState.shop || {})
      el('#feedBtn').disabled = selectedIngredients.size === 0 || !!gameState.game_over
    })
    grid.appendChild(card)
  })
}

function renderDish(dish){
  if(!dish){
    el('#finalImage').src = '/static/assets/final_placeholder.svg'
    el('#scoreArea').textContent = '尚未投喂'
    el('#breakdownArea').textContent = ''
    if(!gameState || !gameState.last_cooking_description) el('#cookingDescription').textContent = '厨房托盘还是空的。'
    return
  }
  el('#finalImage').src = assetPath(dish.final_image)
  el('#scoreArea').textContent = `评分 ${dish.score}`
  el('#breakdownArea').textContent = JSON.stringify(dish.breakdown || {}, null, 2)
  el('#cookingDescription').textContent = dish.cooking_description || ''
}

async function startGame(){
  selectedIngredients.clear()
  steps = []
  selectedTool = null
  const state = await api('/api/game/start', {method:'POST'})
  renderState(state)
  el('#log').textContent = ''
  log('第1天上午：四个区域的异星食材池已生成。')
}

async function forage(){
  const state = await api('/api/game/forage', {
    method:'POST',
    body: JSON.stringify({region: selectedRegion}),
  })
  selectedIngredients.clear()
  steps = []
  renderState(state)
  log(`采集：${state.regions[selectedRegion].name}`)
}

async function companion(){
  const state = await api('/api/game/companion', {method:'POST'})
  selectedIngredients.clear()
  steps = []
  renderState(state)
  log('陪婕梅尼玩：心情上升，但没有进食。')
}

async function buyItem(itemId){
  const state = await api('/api/game/shop/buy', {
    method:'POST',
    body: JSON.stringify({item_id: itemId}),
  })
  renderState(state)
}

async function useItem(itemId){
  const ingredientId = selectedIngredientId()
  if(!ingredientId) return
  const state = await api('/api/game/item/use', {
    method:'POST',
    body: JSON.stringify({item_id: itemId, ingredient_id: ingredientId}),
  })
  selectedIngredients.clear()
  renderState(state)
  log('一次性道具已使用。')
}

async function feed(){
  if(selectedIngredients.size === 0) return
  setLoading(true)
  try{
    const state = await api('/api/game/feed', {
      method:'POST',
      body: JSON.stringify({
        ingredient_ids: Array.from(selectedIngredients),
        steps,
      }),
    })
    selectedIngredients.clear()
    steps = []
    selectedTool = null
    renderState(state)
    log('投喂完成：婕梅尼给出了新的评价。')
  }finally{
    setLoading(false)
  }
}

document.addEventListener('DOMContentLoaded', async ()=>{
  el('#startGame').addEventListener('click', startGame)
  el('#forageBtn').addEventListener('click', forage)
  el('#companionBtn').addEventListener('click', companion)
  el('#feedBtn').addEventListener('click', feed)
  try{
    const state = await api('/api/game/state')
    if(!state.pool_initialized){
      await startGame()
    }else{
      renderState(state)
    }
  }catch(err){
    log(`初始化失败：${err.message}`)
  }
})
