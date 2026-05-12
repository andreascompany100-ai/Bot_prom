export async function POST(req) {
  try {
    const body = await req.json()

    console.log(body)

    const chatId = body?.message?.chat?.id
    const text = body?.message?.text || 'Привет'

    if (!chatId) {
      return Response.json({ ok: true })
    }

    const telegramUrl =
      'https://api.telegram.org/bot' +
      process.env.TELEGRAM_BOT_TOKEN +
      '/sendMessage'

    await fetch(telegramUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        chat_id: chatId,
        text: 'Бот работает 🚀\n\nТы написал: ' + text,
      }),
    })

    return Response.json({ ok: true })
  } catch (error) {
    console.error('WEBHOOK ERROR:', error)

    return new Response('Error', {
      status: 200,
    })
  }
}
