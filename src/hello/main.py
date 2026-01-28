import time
import argparse
from datetime import datetime
from pprint import pprint
from pathlib import Path

from pytz import timezone
import yaml
from loguru import logger
from playwright.sync_api import sync_playwright
import dateutil


TZ = timezone("Canada/Pacific")
FILE_DATE_FMT = r"%Y-%m-%d_%H-%M-%S"

ticket_link = (
    "https://www.whistlerblackcomb.com/plan-your-trip/lift-access/tickets.aspx"
)
start_datetime = datetime.now(tz=TZ)


class Scraper:
    def __init__(self, target_dates: list[datetime.date], headless=True):
        self.target_dates = target_dates
        logger.info("Opening chromium")
        # TODO: close this?
        self.session = sync_playwright().start()

        self.browser = self.session.chromium.launch(headless=headless)
        self.page = None

    def scrape(self) -> dict[str, dict[str, str]]:
        if self.page is not None:
            self.page.close()
        self.page = self.browser.new_page()
        logger.info("Navigating to tickets page")
        self.page.goto(ticket_link)
        out = {}
        for td in self.target_dates:
            logger.info(f"Scraping data for {td}")
            self.set_date(td)
            out[str(td)] = self.get_prices()
        return out

    def set_date(self, date: datetime.date):
        logger.info(f"Setting page date to {date}")
        self.page.click("button.changeButton")
        curr_month = self.page.locator("span.datePicker__month").inner_text()
        curr_year = self.page.locator("span.datePicker__year").inner_text()
        curr_date = dateutil.parser.parse(f"{curr_year} {curr_month}").date()
        months_diff = (date.year - curr_date.year) * 12 + (date.month - curr_date.month)
        logger.info(
            f"Page is currently set to {curr_year} {curr_month}, need to move calendar {months_diff} months forward"
        )

        # TODO: do we need to ever handle backwards skips?
        if months_diff > 0:
            for _ in range(months_diff):
                self.page.click("th.next")
        selector = f'td[data-day="{date.month:02d}/{date.day:02d}/{date.year:04d}"]'

        # Even if we wait for this it doesn't seem to be enough to get the
        # elements populated in time.
        # This also doesn't work if we are setting the date to the current date
        # because no new request is fired
        # api_req_url = f"**/api/LiftAccessApi/GetLiftTickets/{date.year:04d}-{date.month:02d}-{date.day:02d}/**"
        # with self.page.expect_request(api_req_url) as resp:
        #    self.page.click(selector)
        self.page.click(selector)

        # Hacky
        curr_date_actual = dateutil.parser.parse(
            self.page.locator(
                "div.dateInfoRow > span.inputfieldlabel"
            ).first.inner_text()
        ).date()

        if curr_date_actual != date:
            logger.error(f"Failed to set date to {date}")
            raise RuntimeError()

    def get_prices(self, retries=30) -> dict[str, str]:
        # Hacky, elements don't seem to get immediately updated even after
        # we get the data back from the api
        for attempt in range(retries):
            price_elms = self.page.locator("div.liftTickets__numberListItem")
            price_elms_count = price_elms.count()
            if price_elms_count != 4:
                time.sleep(1)
                continue
            out = {}
            for i in range(price_elms_count):
                item = price_elms.nth(i)
                age = item.locator(".c146__agelabel--v1").inner_text()
                price = item.locator(".c146__price--v1").inner_text()
                out[age] = price
            return out
        raise ValueError("Could not parse prices")


def main():
    now_str = datetime.strftime(start_datetime, FILE_DATE_FMT)
    fname = f"{now_str}_whistler_tickets.yaml"
    parser = argparse.ArgumentParser()
    parser.add_argument("-d", "--date", action="append", default=None)
    parser.add_argument("-o", "--outdir", default=".")
    parser.add_argument("--debug", action="store_true")

    args = parser.parse_args()

    if args.date is None:
        target_dates = [start_datetime]
    else:
        target_dates = [dateutil.parser.parse(d) for d in args.date]
    target_dates = [td.date() for td in target_dates]
    logger.info("Scraping ticket data for the following dates:")
    for td in target_dates:
        logger.info(td)

    scraper_dates = []
    for td in target_dates:
        if start_datetime.date() > td:
            logger.warning(f"{td} is a past date, cannot scrape, skipping")
            continue
        scraper_dates.append(td)

    out_dir = Path(args.outdir)

    scraper = Scraper(scraper_dates, headless=not args.debug)
    data = scraper.scrape()
    pprint(data)

    with open(out_dir / fname, "w") as f:
        yaml.dump(data, f)


if __name__ == "__main__":
    main()
