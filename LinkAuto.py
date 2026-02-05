import asyncio
import os
import pandas as pd
from playwright.async_api import async_playwright
import time
async def run(companies):
    username = "shashank.shri985@gmail.com"
    password = "Kinshu@0908"

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        # 1. Open LinkedIn and login
        await page.goto("https://www.linkedin.com/login")
        await page.fill("input#username", username)
        await page.fill("input#password", password)
        await page.click("button[type='submit']")
        await page.wait_for_selector("input[placeholder='Search']",timeout=30000)
        time.sleep(7)
        # 2. Directly go to Alumni page
        await page.goto("https://www.linkedin.com/school/lovely-professional-university/people/")
        await page.wait_for_selector("button[aria-label='Add any company']")
        await page.wait_for_timeout(7000)

        all_data = []
        seen_pairs = set()   # track unique (href, company) pairs

        # Loop through each company
        for company_name in companies:
            # 3. Add filter for company
            await page.click("button[aria-label='Add any company']")
            await page.wait_for_selector("input[placeholder='Add any company']", timeout=7000)
            await page.fill("input[placeholder='Add any company']", company_name)
            time.sleep(5)
            await page.wait_for_selector("li[role='option']", timeout=7000)
            time.sleep(5)
            await page.locator("li[role='option']").first.click()
            await page.wait_for_timeout(7000)
            time.sleep(10)
            await page.wait_for_timeout(7000)
            await page.wait_for_selector('div[class*="org-people-profile-card"]', timeout=10000)
            await page.wait_for_timeout(7000)

            # 4. Collect alumni profile links
            while True:
                tiles = await page.query_selector_all('div[class*="org-people-profile-card"] a[href*="/in/"]')
                for tile in tiles:
                    href = await tile.get_attribute("href")
                    if href and (href, company_name) not in seen_pairs:
                        seen_pairs.add((href, company_name))
                        all_data.append({
                            "Profile URL": href,
                            "Company": company_name
                        })

                # Try to click "Show more results"
                try:
                    view_more = await page.query_selector("button:has-text('Show more results')")
                    if view_more:
                        await view_more.click()
                        await page.wait_for_selector('div[class*="org-people-profile-card"]', timeout=5000)
                        await page.wait_for_timeout(7000)
                    else:
                        break
                except:
                    break

            # 5. Remove the company filter pill
            try:
                remove_button = await page.query_selector(f"button[aria-label='Remove the {company_name} filter']")
                if remove_button:
                    await remove_button.click()
                    await page.wait_for_timeout(5000)
                    time.sleep(10)
            except:
                print(f"Could not remove filter for {company_name}")

        # 6. Save to spreadsheet with company column
        df = pd.DataFrame(all_data)
        df.to_excel("alumni_profiles.xlsx", index=False)

        await browser.close()

if __name__ == "__main__":
    companies = ["Infiniti Retail Limited., A Tata Enterprises(Croma)"]  # add as many as you want
    asyncio.run(run(companies))