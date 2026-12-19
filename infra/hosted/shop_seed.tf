locals {
  # Selected Girls built-ins can also be listed in Shop when discoverability
  # there is useful. Stable synthetic identities keep official Shop works on
  # the same canonical
  # app/listing path as user-published works without creating a login-capable
  # Cognito account or attaching the work to a user's group.
  official_shop_owner_user_id = "4fdc521e5f2642e1afe420ec9f5a931e"
  official_shop_group_id      = "218dbe54f5276416a7634ab10ef33bd4"

  official_shop_directory_sources = {
    shiba-game = {
      app_id       = "bc54fcb0fdca499ebcab0c4de81776a3"
      title        = "しば犬どんぐりキャッチ"
      version      = 1
      source_dir   = "${local.minapp_apps_source_root}/shiba_donguri"
      files        = ["index.html"]
      published_at = "2026-09-13T00:00:00Z"
    }
    shiba-goshujin = {
      app_id       = "478cbf2dbf804d65b433468e632f0a17"
      title        = "ごしゅじんどこわん"
      version      = 1
      source_dir   = "${local.minapp_apps_source_root}/shiba_goshujin"
      files        = ["index.html"]
      published_at = "2026-09-13T00:00:00Z"
    }
    shopping-town = {
      app_id       = "29f96117bb7148289e07e759226cfd1a"
      title        = "おかいもの いくわよ"
      version      = 1
      source_dir   = "${local.minapp_apps_source_root}/shopping_town"
      files        = ["index.html", "rules.js"]
      published_at = "2026-09-13T00:00:00Z"
    }
    ol-home = {
      app_id       = "9b3cd1527777483d8177b6792e7783be"
      title        = "OLさん おうちにかえる"
      version      = 1
      source_dir   = "${local.minapp_apps_source_root}/ol_home"
      files        = ["effects.js", "index.html"]
      published_at = "2026-09-13T00:00:00Z"
    }
    sing-along = {
      app_id       = "9571adacf55c47b4ac772cd48621a08b"
      title        = "うたってみよう"
      version      = 1
      source_dir   = "${local.minapp_apps_source_root}/sing_along"
      files        = ["index.html"]
      excludes     = ["README.md", "test_sing_along.js"]
      published_at = "2026-09-26T00:00:00Z"
    }
    omiai-nekosan = {
      app_id     = "b869eb90c85d8e7c007c0b118a0eaa68"
      title      = "おみあい ねこさん"
      version    = 1
      source_dir = "${local.minapp_apps_source_root}/omiai_nekosan"
      files = [
        "accessories.png",
        "accessories/back_bat_wings_purple.png",
        "accessories/back_butterfly_lavender.png",
        "accessories/back_wings_white.png",
        "accessories/face_glasses_round_pink.png",
        "accessories/head_beret_pink.png",
        "accessories/head_cat_ear_headband_white.png",
        "accessories/head_crown_gold.png",
        "accessories/head_flower_sakura.png",
        "accessories/head_flower_white.png",
        "accessories/head_moon_star.png",
        "accessories/head_party_hat_pink.png",
        "accessories/head_ribbon_cat_pink.png",
        "accessories/head_ribbon_lavender.png",
        "accessories/head_ribbon_pink.png",
        "accessories/head_ribbon_star_lavender.png",
        "accessories/item_fish_blue.png",
        "accessories/neck_bow_bell_pink.png",
        "accessories/neck_collar_bell_pink.png",
        "accessories/neck_collar_heart_lavender.png",
        "accessories/neck_collar_lace_pink.png",
        "characters/partner_bear.png",
        "characters/partner_fawn.png",
        "characters/partner_rabbit.png",
        "characters/partner_squirrel.png",
        "index.html",
        "walk_01.png",
        "walk_02.png",
        "walk_03.png",
        "walk_04.png",
        "walk_05.png",
        "walk_06.png",
        "walk_07.png",
        "walk_08.png",
      ]
      published_at = "2026-09-30T10:58:00Z"
    }
    coordinate-book = {
      app_id     = "d3ec03fcdea27d6f88ae0c783d16f77e"
      title      = "わたしのコーデ帳"
      version    = 4
      source_dir = "${local.minapp_apps_source_root}/coordinate_book"
      files = [
        "bottom_001.webp",
        "ui/bag.webp",
        "ui/blue-button.webp",
        "ui/bottom.webp",
        "ui/bottom_001.webp",
        "ui/closet.webp",
        "ui/diary.webp",
        "ui/doll.webp",
        "ui/dress.webp",
        "ui/hair.webp",
        "ui/heart.webp",
        "ui/home.webp",
        "ui/lace.webp",
        "ui/lavender-bow.webp",
        "ui/lavender-ribbon.webp",
        "ui/more.webp",
        "ui/outer.webp",
        "ui/pink-bow.webp",
        "ui/pink-ribbon.webp",
        "ui/rug.webp",
        "ui/shoes.webp",
        "ui/sparkle.webp",
        "ui/star.webp",
        "ui/tab-bow.webp",
        "ui/title.webp",
        "ui/top.webp",
        "ui/top_001.webp",
        "ui/top_002.webp",
        "ui/top_003.webp",
        "ui/top_004.webp",
        "ui/top_005.webp",
        "ui/top_006.webp",
        "ui/top_007.webp",
        "ui/top_008.webp",
        "ui/top_009.webp",
        "ui/top_010.webp",
        "index.html",
        "style.css",
        "top_001.webp",
        "top_002.webp",
        "top_003.webp",
        "top_004.webp",
        "top_005.webp",
        "top_006.webp",
        "top_007.webp",
        "top_008.webp",
        "top_009.webp",
        "top_010.webp",
      ]
      excludes     = ["coordinate_book.png", "editor.html", "sample.png", "test.html", "tops_sheet_001.png", "tools"]
      published_at = "2026-12-17T13:01:00Z"
    }
  }

  official_shop_icons = {
    shiba-game      = "${local.minapp_apps_source_root}/shiba_donguri/icon.webp"
    shiba-goshujin  = "${local.minapp_apps_source_root}/shiba_goshujin/icon.webp"
    shopping-town   = "${local.minapp_apps_source_root}/shopping_town/icon.webp"
    ol-home         = "${local.minapp_apps_source_root}/ol_home/icon.webp"
    coordinate-book = "${local.minapp_apps_source_root}/coordinate_book/icon.webp"
    omiai-nekosan   = "${local.minapp_apps_source_root}/omiai_nekosan/icon.webp"
  }
}

data "archive_file" "official_shop_directory_source" {
  for_each = local.official_shop_directory_sources

  type        = "zip"
  source_dir  = each.value.source_dir
  excludes    = each.key == "coordinate-book" ? sort(tolist(setsubtract(fileset(each.value.source_dir, "**"), toset(each.value.files)))) : concat(["icon.webp"], try(each.value.excludes, []))
  output_path = "${path.module}/minapp-hosted-shop-${each.key}-v${each.value.version}.zip"
}

locals {
  official_shop_apps = var.edition == "girls" ? merge(
    {
      drawing = {
        app_id       = "ecb3cb6a08e05305668a952cbdae435b"
        title        = "パステルおえかき"
        version      = 1
        source       = "${local.minapp_apps_source_root}/minapp_drawing.zip"
        files        = ["index.html"]
        published_at = "2026-09-13T00:00:00Z"
      }
    },
    {
      for key, app in local.official_shop_directory_sources : key => {
        app_id       = app.app_id
        title        = app.title
        version      = app.version
        source       = data.archive_file.official_shop_directory_source[key].output_path
        files        = app.files
        published_at = app.published_at
      }
    }
  ) : {}
}

# Official shop works are ordinary immutable published ZIPs. Keeping them under
# hosted/published means launch, download, reporting and Runtime all continue to
# use HostedShopBackend's existing validation instead of a special-case route.
resource "aws_s3_object" "official_shop_app" {
  for_each = local.official_shop_apps

  bucket       = aws_s3_bucket.published.id
  key          = "hosted/published/official-shop/${each.value.app_id}/v${each.value.version}/source.zip"
  source       = each.value.source
  source_hash  = filesha256(each.value.source)
  content_type = "application/zip"

  metadata = {
    sha256 = filesha256(each.value.source)
  }

  depends_on = [
    aws_s3_bucket_server_side_encryption_configuration.published,
    aws_s3_bucket_public_access_block.published,
    terraform_data.account_guard,
  ]
}

# list_shop_apps resolves every listing owner through USER#{id}/PROFILE. This
# profile is display-only; deliberately no AUTH row or Cognito user is created.
resource "aws_dynamodb_table_item" "official_shop_owner" {
  count = var.edition == "girls" ? 1 : 0

  table_name = aws_dynamodb_table.main.name
  hash_key   = aws_dynamodb_table.main.hash_key
  range_key  = aws_dynamodb_table.main.range_key

  item = jsonencode({
    pk           = { S = "USER#${local.official_shop_owner_user_id}" }
    sk           = { S = "PROFILE" }
    entity       = { S = "user" }
    user_id      = { S = local.official_shop_owner_user_id }
    auth_subject = { S = "official-shop" }
    login_id     = { S = "みんアプ公式" }
    role         = { S = "user" }
    status       = { S = "active" }
  })
}

resource "aws_dynamodb_table_item" "official_shop_app" {
  for_each = local.official_shop_apps

  table_name = aws_dynamodb_table.main.name
  hash_key   = aws_dynamodb_table.main.hash_key
  range_key  = aws_dynamodb_table.main.range_key

  item = jsonencode(merge(
    {
      pk                   = { S = "APP#${each.value.app_id}" }
      sk                   = { S = "META" }
      entity               = { S = "app" }
      app_id               = { S = each.value.app_id }
      group_id             = { S = local.official_shop_group_id }
      title                = { S = each.value.title }
      owner_user_id        = { S = local.official_shop_owner_user_id }
      source_kind          = { S = "official_shop" }
      editable             = { BOOL = false }
      created_at           = { S = each.value.published_at }
      shop_visibility      = { S = "listed" }
      shop_listed_at       = { S = each.value.published_at }
      published_version    = { N = tostring(each.value.version) }
      published_key        = { S = aws_s3_object.official_shop_app[each.key].key }
      published_sha256     = { S = filesha256(each.value.source) }
      published_files_json = { S = jsonencode(each.value.files) }
      published_at         = { S = each.value.published_at }
    },
    try(
      {
        thumbnail_bytes        = { B = filebase64(local.official_shop_icons[each.key]) }
        thumbnail_content_type = { S = "image/webp" }
        thumbnail_updated_at   = { S = each.value.published_at }
      },
      {},
    ),
  ))
}

resource "aws_dynamodb_table_item" "official_shop_listing" {
  for_each = local.official_shop_apps

  table_name = aws_dynamodb_table.main.name
  hash_key   = aws_dynamodb_table.main.hash_key
  range_key  = aws_dynamodb_table.main.range_key

  item = jsonencode({
    pk            = { S = "SHOP" }
    sk            = { S = "APP#${each.value.app_id}" }
    entity        = { S = "shop_listing" }
    app_id        = { S = each.value.app_id }
    owner_user_id = { S = local.official_shop_owner_user_id }
    listed_at     = { S = each.value.published_at }
  })

  depends_on = [aws_dynamodb_table_item.official_shop_app]
}

# Girls built-ins that are not duplicated into Shop:
# - memo: planned, not implemented yet
# - novel-starter: novel
# - minappchi: minappchi
# sing-along is intentionally also listed in Shop so users can discover and
# launch the official karaoke app there.
# novel_editor is an authoring tool that requires minapp.authoring and is not a
# standalone Runtime work, so it is not a Shop listing either.
