export async function POST(req) {
  try {
    const body = await req.json()

    console.log('Telegram update:', body)

    return Response.json({
      ok: true,
    })
  } catch (error) {
    console.error(error)

    return Response.json(
      {
        ok: false,
        error: 'Webhook error',
      },
      {
        status: 500,
      }
    )
  }
}
