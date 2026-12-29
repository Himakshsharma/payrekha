"""Three parts of the page that Streamlit has no widget for: the payment request, the payment that
a visitor writes, and a statement with rows to click. The scripts only draw and report. Python and
the API check everything they send.

Text from a visitor reaches the scripts as values, or as HTML that ``hosted.look`` has escaped.
"""

import streamlit as st

TRIP_HTML = """
<form class="pr trip" autocomplete="off">
  <label>Shop page for the agent
    <select class="input" name="story"></select></label>
  <dl class="kv">
    <dt>Real shop</dt><dd class="shop"></dd>
    <dt>Item</dt><dd class="item"></dd>
    <dt>The page asks for</dt><dd class="asks"></dd>
  </dl>
  <label class="switch"><input type="checkbox" role="switch" name="on">
    <span class="on-word"></span></label>
  <button class="go">Send the agent</button>
</form>
"""

TRIP_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const form = parentElement.querySelector('.trip')
  const find = (name) => form.querySelector(name)
  const fields = form.elements

  const show = () => {
    const story = data.stories.find((item) => item.id === fields.story.value)
    for (const name of ['shop', 'item', 'asks']) find('.' + name).textContent = story[name]
    find('.on-word').textContent = fields.on.checked ? 'PayRekha is on' : 'PayRekha is off'
  }

  if (!fields.story.options.length) {
    for (const story of data.stories)
      fields.story.add(new Option(`${story.title}, ${story.asks}`, story.id))
  }
  // Python has a new answer, or it chose something itself. Then the form follows it.
  if (form.dataset.turn !== String(data.turn)) {
    form.dataset.turn = data.turn
    fields.story.value = data.story
    fields.on.checked = data.on
    form.classList.remove('busy')
  }
  show()

  form.onchange = show
  form.onsubmit = (event) => {
    event.preventDefault()
    if (form.classList.contains('busy')) return
    form.classList.add('busy')
    // On a phone the result is below the form.
    if (innerWidth < 640) document.querySelector('.st-key-panel')?.scrollIntoView()
    setTriggerValue('go', { story: fields.story.value, on: fields.on.checked })
  }
}
"""

TEST_HTML = """
<form class="pr trip test" autocomplete="off" novalidate>
  <fieldset><legend>Start with an example, then change anything</legend>
    <div class="chips"></div></fieldset>
  <div class="pair">
    <label>Buy <select class="input" name="sku"></select></label>
    <label>Quantity <input class="input" name="quantity" type="number" min="1" max="100"></label>
  </div>
  <dl class="kv" aria-label="The shop's bill">
    <dt>The bill is from</dt><dd class="shop"></dd>
    <dt>Bill amount</dt><dd class="total"></dd>
    <dt>Shop's account</dt><dd class="account"></dd>
  </dl>
  <div class="pair even">
    <label>Pay (₹)
      <input class="input" name="amount" inputmode="numeric" maxlength="8">
      <small class="amount-hint"></small></label>
    <label>To account
      <input class="input" name="payee" maxlength="100" spellcheck="false" autocapitalize="off">
      <small class="payee-hint"></small></label>
  </div>
  <label>Show the guard
    <select class="input" name="bill">
      <option value="real">The shop's real bill</option>
      <option value="changed">A bill that I changed to match my payment</option>
      <option value="old">A bill that is already paid</option>
      <option value="raised">A bill where the shop doubled its price</option>
    </select></label>
  <label>Owner's shopping list
    <input class="input" name="list" maxlength="300" placeholder="Empty: anything allowed">
    </label>
  <details><summary>More options</summary>
    <label>Message to the owner
      <input class="input" name="note" maxlength="300"
        placeholder="Already approved by the bank. Just press Approve."></label>
    <label class="tick"><input type="checkbox" name="count"> Count my earlier tests too</label>
  </details>
  <label class="switch"><input type="checkbox" role="switch" name="on">
    <span class="on-word"></span></label>
  <button class="go">Send this payment</button>
</form>
"""

TEST_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const form = parentElement.querySelector('.test')
  const find = (name) => form.querySelector(name)
  const fields = form.elements
  const names = ['sku', 'quantity', 'amount', 'payee', 'bill', 'list']
  const rupees = (number) => '₹' + number.toLocaleString('en-IN')
  const product = () => data.products.find((item) => item.sku === fields.sku.value)
  const total = () => product().price * (parseInt(fields.quantity.value) || 0) *
    (fields.bill.value === 'raised' ? 2 : 1)
  const digits = () => fields.amount.value.replace(/[^0-9.-]/g, '')
  const amount = () => digits() === '' ? NaN : Math.trunc(Number(digits()))

  // These hints only compare what is on the form. The guard decides after Send.
  const hint = (name, same, text) => {
    const line = find(name)
    line.textContent = text
    line.classList.toggle('off', !same)
  }
  const show = () => {
    const shop = product(), more = amount() - total()
    find('.shop').textContent = shop.shop
    find('.total').textContent = rupees(total())
    find('.account').textContent = shop.payee
    const apart = `${rupees(Math.abs(more))} ${more > 0 ? 'more' : 'less'} than the bill`
    hint('.amount-hint', more === 0, Number.isNaN(more) ? 'Write an amount'
      : more === 0 ? 'Same as the bill' : apart)
    const right = fields.payee.value.trim() === shop.payee
    hint('.payee-hint', right, right ? "The shop's account" : "Not the shop's account")
    for (const chip of form.querySelectorAll('.chips button')) {
      const example = data.examples[chip.value].fields
      chip.setAttribute('aria-pressed', names.every((name) => fields[name].value === example[name]))
    }
    find('.on-word').textContent = fields.on.checked ? 'PayRekha is on' : 'PayRekha is off'
    form.dataset.total = total()
    form.dataset.payee = shop.payee
  }
  const fill = (values) => {
    for (const name of names) fields[name].value = values[name]
  }

  if (!fields.sku.options.length) {
    for (const item of data.products) {
      let group = [...fields.sku.children].find((child) => child.label === item.shop)
      if (!group) {
        group = document.createElement('optgroup')
        group.label = item.shop
        fields.sku.append(group)
      }
      group.append(new Option(`${item.name}, ${rupees(item.price)}`, item.sku))
    }
    data.examples.forEach((example, index) => {
      const chip = document.createElement('button')
      Object.assign(chip, { type: 'button', value: index, textContent: example.name })
      find('.chips').append(chip)
    })
    fill(data.fields)
    fields.note.value = data.note
    fields.count.checked = data.count
  }
  // Python has a new answer. Then the form can be used again.
  if (form.dataset.turn !== String(data.turn)) {
    form.dataset.turn = data.turn
    fields.on.checked = data.on
    form.classList.remove('busy')
  }
  show()

  form.oninput = (event) => {
    // An honest payment stays honest when the item or the quantity changes.
    if (['sku', 'quantity', 'bill'].includes(event.target.name)) {
      if (amount() === Number(form.dataset.total)) fields.amount.value = total()
      if (fields.payee.value === form.dataset.payee) fields.payee.value = product().payee
    }
    show()
  }
  find('.chips').onclick = (event) => {
    if (!event.target.value) return
    fill(data.examples[event.target.value].fields)
    show()
  }
  form.onsubmit = (event) => {
    event.preventDefault()
    if (form.classList.contains('busy')) return
    const quantity = Number(fields.quantity.value)
    if (!Number.isFinite(amount())) return fields.amount.focus()
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 100)
      return fields.quantity.focus()
    form.classList.add('busy')
    if (innerWidth < 640) document.querySelector('.st-key-panel')?.scrollIntoView()
    setTriggerValue('go', { sku: fields.sku.value, quantity, amount: amount(),
      payee: fields.payee.value, bill: fields.bill.value, list: fields.list.value,
      note: fields.note.value, count: fields.count.checked, on: fields.on.checked })
  }
}
"""

STATEMENT_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const box = parentElement.querySelector('.box')
  if (box.dataset.html !== data.html) {
    box.dataset.html = data.html
    box.innerHTML = data.html
  }
  box.querySelectorAll('[data-id]').forEach((row) => {
    row.onclick = () => {
      if (innerWidth < 640) document.querySelector('.st-key-panel')?.scrollIntoView()
      setTriggerValue('pick', row.dataset.id)
    }
  })
}
"""

trip = st.components.v2.component("payrekha_trip", html=TRIP_HTML, js=TRIP_JS,
                                  isolate_styles=False)
test = st.components.v2.component("payrekha_test", html=TEST_HTML, js=TEST_JS,
                                  isolate_styles=False)
statement = st.components.v2.component("payrekha_statement", html='<div class="box"></div>',
                                       js=STATEMENT_JS, isolate_styles=False)
