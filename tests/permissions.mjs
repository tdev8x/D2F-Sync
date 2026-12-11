import assert from 'node:assert/strict'
import {randomBytes} from 'node:crypto'
import {createRequire} from 'node:module'

const {chromium}=createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE||'playwright-core')
const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'msedge',headless:true})
try {
  const page=await browser.newPage()
  const click=name=>page.getByRole('button',{name,exact:true}).click()
  const password=randomBytes(18).toString('hex')
  const cid=process.env.FIXTURE_ID
  assert.match(cid,/^[a-f0-9]{64}$/)
  await page.goto(process.env.TEST_URL)
  await page.getByLabel('Tên đăng nhập').fill('test-admin')
  await page.getByLabel('Mật khẩu',{exact:true}).fill(password)
  await page.getByLabel('Mã thiết lập từ máy chủ').fill(process.env.SETUP_TOKEN)
  await click('Tạo tài khoản')
  await click('Quản trị')
  async function permissions(){
    await click('Quyền dừng container')
    await page.getByLabel('Container ứng dụng').selectOption(cid)
  }
  await permissions()
  await page.getByLabel('Mật khẩu quản trị').fill('wrong-password')
  await click('Cấp quyền dừng')
  await page.getByRole('alert').filter({hasText:'Cần xác thực lại'}).waitFor()
  await page.getByLabel('Mật khẩu quản trị').fill(password)
  await click('Cấp quyền dừng')
  await page.getByRole('button',{name:'Thu hồi quyền dừng'}).waitFor()
  await click('Đóng')
  await click('Tác vụ')
  await click('Tạo tác vụ')
  await page.getByLabel('Tên tác vụ').fill('Stop permission fixture')
  await page.locator('[data-group="container"]').click()
  await page.getByRole('checkbox',{name:'app-fixture',exact:true}).check()
  await page.getByText('Nhập thủ công và tùy chọn nâng cao',{exact:true}).click()
  await page.getByLabel('Dừng container đã chọn khi đóng gói').check()
  await click('Lưu tác vụ')
  await click('Chạy ngay')
  await page.locator('.history-row .status').filter({hasText:'Thành công'}).first().waitFor({timeout:90000})
  await click('Quản trị')
  await permissions()
  await page.getByLabel('Mật khẩu quản trị').fill(password)
  await click('Thu hồi quyền dừng')
  await page.getByRole('button',{name:'Cấp quyền dừng'}).waitFor()
  await click('Đóng')
  await click('Tác vụ')
  await click('Chạy ngay')
  await page.locator('.history-row .status').filter({hasText:'Thất bại'}).first().waitFor({timeout:90000})
  console.log('PASS admin password, WebUI grant, backup with stop, revoke, denied subsequent run')
} finally {
  await browser.close()
}
