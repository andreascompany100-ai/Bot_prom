export async function POST(req) {
  try {
    const body = await req.json()

    const message = body.message
    const chatId = message?.chat?.id
    const text = message?.text

    if (chatId) {
      await fetch(
        `https://api.telegram.org/bot${process.env.TELEGRAM_BOT_TOKEN}/sendMessage`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            chat_id: chatId,
            text: `Ты написал: ${text}`,
          }),
        }
      )
    }

    return Response.json({ ok: true })
  } catch (error) {
    console.error(error)

    return Response.json(
      {
        ok: false,
      },
      {
        status: 500,
      }
    )
  }
}
