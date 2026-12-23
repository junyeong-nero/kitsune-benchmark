"""Deliver a MiniWoB CLI screenshot as an image, not a marker or a temporary file path."""
import base64
import json
import re
import subprocess
import sys


def capture(arm, command, target, url):
    # The harness supplies all arguments. Check the bound page both before and after capture;
    # a changed page must never send an unrelated tab's pixels to the agent.
    check = f'if (await page.url() !== {json.dumps(url)}) throw Error("Not the task page");\n'
    if arm == 'aside':
        command = [*command, '--json']
        script = (f'await attachBrowserTab({json.dumps(target)});\n' + check +
                  'const image = await page.screenshot();\n' + check + 'display(image);')
    elif arm == 'egolite':
        script = (f'const page = (await taskSpace({int(target)})).page("p1");\n' + check +
                  'const {data} = await page.cdp("Page.captureScreenshot", {format:"png"});\n' + check +
                  'console.log("IMAGE=" + data);')
    else:
        raise ValueError('unknown CLI')
    result = subprocess.run(command, input=script, text=True, capture_output=True, timeout=30, check=True)
    if arm == 'aside':
        run = json.loads(result.stdout)['run']
        if run.get('error'):
            raise ValueError('Aside capture failed')
        image, = [part for part in run['content'] if part['type'] == 'image']
        data = image['data']
    else:
        data, = re.findall(r'^IMAGE=([A-Za-z0-9+/=]+)$', result.stdout + '\n' + result.stderr, re.MULTILINE)
    pixels = base64.b64decode(data, validate=True)
    if pixels.startswith(b'\x89PNG\r\n\x1a\n'):
        return pixels, 'png'
    if pixels.startswith(b'\xff\xd8\xff'):
        return pixels, 'jpeg'
    raise ValueError('expected PNG or JPEG')


if __name__ == '__main__':
    from mcp.server.fastmcp import FastMCP, Image

    server = FastMCP('pilot-image')
    config = json.loads(sys.argv[1])

    @server.tool()
    def task_screenshot() -> Image:
        """View the current MiniWoB task tab as an image after navigating it with ./browser."""
        try:
            data, fmt = capture(*config)
        except (ValueError, KeyError, OSError, subprocess.SubprocessError):
            raise RuntimeError('Could not capture the designated task tab. Check its URL and CLI connection.') from None
        return Image(data=data, format=fmt)

    server.run()
