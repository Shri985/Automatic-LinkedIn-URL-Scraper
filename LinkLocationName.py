import asyncio
import os
import csv
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError

OUTPUT_CSV = "alumni_profiles_new_inc.csv"

# NOTE: synchronous function (not async) so it can safely run in run_in_executor
def append_rows_to_csv(rows, filename=OUTPUT_CSV):
    file_exists = os.path.exists(filename)
    with open(filename, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["Profile URL", "Location", "Name", "Summary"])
        if not file_exists:
            writer.writeheader()
        for r in rows:
            writer.writerow(r)

async def run(locations, username="shashank.shri985@gmail.com", password="Kinshu@0908"):
    loop = asyncio.get_event_loop()
    seen_pairs = set()
    # preload existing file to avoid duplicates across runs
    if os.path.exists(OUTPUT_CSV):
        try:
            with open(OUTPUT_CSV, newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    seen_pairs.add((row.get("Profile URL"), row.get("Location")))
        except Exception:
            pass

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        # login
        await page.goto("https://www.linkedin.com/login", timeout=60000)
        await page.fill("input#username", username)
        await page.fill("input#password", password)
        await page.click("button[type='submit']")
        try:
            await page.wait_for_selector("input[placeholder='Search']", timeout=30000)
        except PlaywrightTimeoutError:
            await page.wait_for_load_state("networkidle")

        # navigate to alumni page
        await page.goto("https://www.linkedin.com/school/lovely-professional-university/people/", timeout=60000)

        # wait for some location-related control to appear (be forgiving with timeouts)
        try:
            await page.wait_for_selector(
                "button[aria-label*='location'], button:has-text('Add a location'), button:has-text('Add any location')",
                timeout=20000
            )
        except PlaywrightTimeoutError:
            # continue anyway; we'll attempt clicks with fallbacks per location
            pass

        for location_name in locations:
            # open location filter - try a few common possibilities
            try:
                await page.click("button[aria-label*='location']", timeout=10000)
            except PlaywrightTimeoutError:
                try:
                    await page.click("button:has-text('Add a location')", timeout=10000)
                except PlaywrightTimeoutError:
                    try:
                        await page.click("button:has-text('Add any location')", timeout=10000)
                    except PlaywrightTimeoutError:
                        # as last fallback click any button that mentions "location" or "Add"
                        try:
                            await page.click("button:has-text('Add')", timeout=10000)
                        except Exception:
                            pass

            # try several input placeholders that LinkedIn might use for location
            input_selector_candidates = [
                "input[placeholder='Add a location']",
                "input[placeholder='Add any location']",
                "input[placeholder='Add a city or region']",
                "input[placeholder='Add a city']",
                "input[placeholder='Search location']",
                "input"
            ]
            filled = False
            for sel in input_selector_candidates:
                try:
                    await page.wait_for_selector(sel, timeout=8000)
                    await page.fill(sel, location_name)
                    filled = True
                    break
                except PlaywrightTimeoutError:
                    continue
                except Exception:
                    continue
            if not filled:
                # try a generic fill (may or may not work depending on page)
                try:
                    await page.fill("input", location_name)
                except Exception:
                    pass

            # pick first suggested option if present
            try:
                await page.wait_for_selector("li[role='option']", timeout=10000)
                await page.locator("li[role='option']").first.click()
            except PlaywrightTimeoutError:
                try:
                    await page.keyboard.press("Enter")
                except Exception:
                    pass
            except Exception:
                pass

            try:
                await page.wait_for_selector(
                    'div[class*="org-people-profile-card"], a[href*="/in/"]',
                    timeout=15000
                )
            except PlaywrightTimeoutError:
                pass

            iteration = 0
            max_iterations = 200
            while iteration < max_iterations:
                iteration += 1

                # FIRST: try to get proper profile cards
                cards = await page.query_selector_all('div[class*="org-people-profile-card"]')

                new_rows = []

                if cards:
                    for card in cards:
                        # link inside card
                        try:
                            link_el = await card.query_selector('a[href*="/in/"]')
                        except Exception:
                            link_el = None

                        if not link_el:
                            continue

                        try:
                            href = await link_el.get_attribute("href")
                        except Exception:
                            href = None

                        if not href:
                            continue

                        if href.startswith("/"):
                            href = "https://www.linkedin.com" + href

                        # Extract NAME from card
                        name_text = ""
                        name_selector_candidates = [
                            '.org-people-profile-card__profile-title span',
                            '.org-people-profile-card__profile-title',
                            '.artdeco-entity-lockup__title span',
                            '.artdeco-entity-lockup__title',
                            'span[dir="auto"]',
                            'span[aria-hidden="true"]',
                        ]

                        for nsel in name_selector_candidates:
                            try:
                                name_el = await card.query_selector(nsel)
                                if name_el:
                                    txt = (await name_el.inner_text() or "").strip()
                                    if txt:
                                        # normalize whitespace
                                        name_text = " ".join(txt.split())
                                        break
                            except Exception:
                                continue

                        # fallback: anchor text
                        if not name_text:
                            try:
                                txt = (await link_el.inner_text() or "").strip()
                                if txt:
                                    name_text = " ".join(txt.split())
                            except Exception:
                                pass

                        # Extract SUMMARY from card (headline / role / snippet)
                        summary_text = ""
                        summary_selector_candidates = [
                            '.org-people-profile-card__profile-subtitle',
                            '.org-people-profile-card__subtitle',
                            '.org-people-profile-card__profile-snippet',
                            '.org-people-profile-card__profile-details',
                            '.artdeco-entity-lockup__subtitle',
                            '.artdeco-entity-lockup__caption',
                            'p',  # last-resort: paragraph within card
                            'div[class*="profile-snippet"]',
                            'div[class*="subtitle"]',
                            'span[dir="ltr"]',
                        ]

                        for ssel in summary_selector_candidates:
                            try:
                                s_el = await card.query_selector(ssel)
                                if s_el:
                                    s_txt = (await s_el.inner_text() or "").strip()
                                    if s_txt:
                                        summary_text = " ".join(s_txt.split())
                                        break
                            except Exception:
                                continue

                        # Another fallback: check sibling elements around the anchor
                        if not summary_text:
                            try:
                                parent = await link_el.evaluate_handle("el => el.closest('div')")
                                if parent:
                                    try:
                                        sibling_p = await parent.as_element().query_selector("p")
                                        if sibling_p:
                                            s_txt = (await sibling_p.inner_text() or "").strip()
                                            if s_txt:
                                                summary_text = " ".join(s_txt.split())
                                    except Exception:
                                        pass
                            except Exception:
                                pass

                        pair = (href, location_name)
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            new_rows.append({
                                "Profile URL": href,
                                "Location": location_name,
                                "Name": name_text,
                                "Summary": summary_text,
                            })
                else:
                    # FALLBACK: old behavior (just find all anchors)
                    anchors = await page.query_selector_all(
                        'div[class*="org-people-profile-card"] a[href*="/in/"], a[href*="/in/"]'
                    )
                    for a in anchors:
                        try:
                            href = await a.get_attribute("href")
                        except Exception:
                            href = None
                        if not href:
                            continue

                        if href.startswith("/"):
                            href = "https://www.linkedin.com" + href

                        name_text = ""
                        try:
                            txt = (await a.inner_text() or "").strip()
                            if txt:
                                name_text = " ".join(txt.split())
                        except Exception:
                            pass

                        # Try to find a nearby summary (e.g., next sibling or parent caption)
                        summary_text = ""
                        try:
                            parent = await a.evaluate_handle("el => el.closest('div')")
                            if parent:
                                try:
                                    s_el = await parent.as_element().query_selector('.org-people-profile-card__profile-subtitle, .artdeco-entity-lockup__subtitle, p, span[dir=\"ltr\"]')
                                    if s_el:
                                        s_txt = (await s_el.inner_text() or "").strip()
                                        if s_txt:
                                            summary_text = " ".join(s_txt.split())
                                except Exception:
                                    pass
                        except Exception:
                            pass

                        pair = (href, location_name)
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            new_rows.append({
                                "Profile URL": href,
                                "Location": location_name,
                                "Name": name_text,
                                "Summary": summary_text,
                            })

                if new_rows:
                    # run CSV write in threadpool so it doesn't block the event loop
                    try:
                        await loop.run_in_executor(None, append_rows_to_csv, new_rows)
                    except Exception:
                        # last-resort: write synchronously (should be rare)
                        append_rows_to_csv(new_rows)

                # find and click "Show more results" or fallback to scrolling
                try:
                    view_more = await page.query_selector(
                        "button:has-text('Show more results'), button:has-text('Show more')"
                    )
                    if view_more:
                        try:
                            await view_more.scroll_into_view_if_needed(timeout=5000)
                        except Exception:
                            pass
                        try:
                            await view_more.click()
                        except Exception:
                            await page.evaluate("(btn) => btn.click()", view_more)
                        await page.wait_for_timeout(1500)
                        await page.wait_for_selector(
                            'div[class*="org-people-profile-card"], a[href*="/in/"]',
                            timeout=7000
                        )
                        continue
                    else:
                        # fallback: scroll
                        break_condition = False
                        try:
                            await page.evaluate("window.scrollBy(0, document.body.scrollHeight)")
                            await page.wait_for_timeout(1500)
                            anchors_after = await page.query_selector_all(
                                'div[class*="org-people-profile-card"] a[href*="/in/"], a[href*="/in/"]'
                            )
                            if len(anchors_after) == 0:
                                break_condition = True
                        except Exception:
                            break_condition = True
                        if break_condition:
                            break
                        else:
                            continue
                except Exception:
                    try:
                        await page.evaluate("window.scrollBy(0, document.body.scrollHeight)")
                        await page.wait_for_timeout(1500)
                        anchors_after = await page.query_selector_all(
                            'div[class*="org-people-profile-card"] a[href*="/in/"], a[href*="/in/"]'
                        )
                        if len(anchors_after) == 0:
                            break
                        else:
                            continue
                    except Exception:
                        break

            # remove the filter pill for this location
            try:
                remove_button = await page.query_selector(
                    f"button[aria-label='Remove the {location_name} filter']"
                )
                if remove_button:
                    await remove_button.click()
                    await page.wait_for_timeout(700)
                else:
                    # fallback selectors for removing filter/pill
                    pill_close = await page.query_selector(
                        "button[aria-label*='Remove'], button[title='Remove'], button:has-text('Remove')"
                    )
                    if pill_close:
                        await pill_close.click()
                        await page.wait_for_timeout(700)
            except Exception:
                pass

            await page.wait_for_timeout(600)

        await browser.close()

if __name__ == "__main__":
    locations = [
        "Ontario"
    ]
    asyncio.run(run(locations))
